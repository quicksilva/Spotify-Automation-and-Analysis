from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import tekore as tk

from spotify_tools.input_artists import parse_artist_identifier


class ResolutionError(RuntimeError):
    pass


def _dataclass_compat(*args: object, **kwargs: object):
    if sys.version_info < (3, 10):
        kwargs.pop("slots", None)
    return dataclass(*args, **kwargs)


@_dataclass_compat(slots=True)
class ArtistCandidate:
    id: str
    name: str
    followers_total: int | None = None
    genres: list[str] | None = None
    popularity: int | None = None


@_dataclass_compat(slots=True)
class ResolvedArtist:
    input_value: str
    artist_id: str
    name: str


@_dataclass_compat(slots=True)
class ResolutionResult:
    resolved: list[ResolvedArtist]
    unresolved: list[str]


def resolve_artists(
    spotify: tk.Spotify,
    artist_inputs: list[str],
    cache_path: Path,
    non_interactive: bool,
) -> ResolutionResult:
    cache = _load_cache(cache_path)
    resolved: list[ResolvedArtist] = []
    unresolved: list[str] = []
    cache_updated = False

    for raw_input in artist_inputs:
        artist_id = parse_artist_identifier(raw_input)
        if artist_id:
            artist = _get_artist(spotify, artist_id)
            if artist:
                resolved.append(
                    ResolvedArtist(
                        input_value=raw_input,
                        artist_id=artist.id,
                        name=artist.name,
                    )
                )
                continue
            _handle_unresolved(raw_input, non_interactive, unresolved, "Spotify artist ID not found.")
            continue

        cache_key = raw_input.strip().lower()
        cached_artist_id = cache.get(cache_key)
        if isinstance(cached_artist_id, str):
            artist = _get_artist(spotify, cached_artist_id)
            if artist:
                resolved.append(
                    ResolvedArtist(
                        input_value=raw_input,
                        artist_id=artist.id,
                        name=artist.name,
                    )
                )
                continue

        artist_candidates = _search_artist_candidates(spotify, raw_input)
        if not artist_candidates:
            _handle_unresolved(raw_input, non_interactive, unresolved, "No artist search results.")
            continue

        chosen = _choose_candidate(
            spotify=spotify,
            query=raw_input,
            candidates=artist_candidates,
            non_interactive=non_interactive,
            unresolved=unresolved,
        )
        if chosen is None:
            continue

        resolved.append(
            ResolvedArtist(
                input_value=raw_input,
                artist_id=chosen.id,
                name=chosen.name,
            )
        )
        cache[cache_key] = chosen.id
        cache_updated = True

    if cache_updated:
        _save_cache(cache_path, cache)

    return ResolutionResult(resolved=resolved, unresolved=unresolved)


def _handle_unresolved(
    raw_input: str,
    non_interactive: bool,
    unresolved: list[str],
    reason: str,
) -> None:
    if non_interactive:
        raise ResolutionError(f"Unable to resolve '{raw_input}': {reason}")
    unresolved.append(raw_input)


def _get_artist(spotify: tk.Spotify, artist_id: str) -> ArtistCandidate | None:
    return _get_artist_candidate_by_id(spotify, artist_id)


def _get_artist_candidate_by_id(spotify: tk.Spotify, artist_id: str) -> ArtistCandidate | None:
    response = spotify.send(tk.Request(method="GET", url=f"artists/{artist_id}"))
    if response.status_code != 200:
        logging.debug(
            "Spotify artist lookup failed for id=%s: HTTP %s",
            artist_id,
            response.status_code,
        )
        return None
    payload = response.content or {}
    if not isinstance(payload, dict):
        return None
    artist_id_value = payload.get("id")
    name_value = payload.get("name")
    if not isinstance(artist_id_value, str) or not isinstance(name_value, str):
        return None
    return ArtistCandidate(id=artist_id_value, name=name_value)


def _search_artist_candidates(
    spotify: tk.Spotify,
    query: str,
) -> list[ArtistCandidate]:
    response = spotify.send(
        tk.Request(
            method="GET",
            url="search",
            params={
                "q": query,
                "type": "artist",
                "limit": 5,
                "offset": 0,
            },
        )
    )
    if response.status_code != 200:
        logging.error(
            "Spotify search failed for query %r: HTTP %s",
            query,
            response.status_code,
        )
        return []
    payload = response.content or {}
    if not isinstance(payload, dict):
        return []
    artists = payload.get("artists")
    if not isinstance(artists, dict):
        return []
    items = artists.get("items")
    if not isinstance(items, list):
        return []

    results: list[ArtistCandidate] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        artist_id = item.get("id")
        name = item.get("name")
        if not isinstance(artist_id, str) or not isinstance(name, str):
            continue
        followers_total: int | None = None
        followers = item.get("followers")
        if isinstance(followers, dict):
            total = followers.get("total")
            if isinstance(total, int):
                followers_total = total

        genres: list[str] | None = None
        raw_genres = item.get("genres")
        if isinstance(raw_genres, list):
            genres = [g for g in raw_genres if isinstance(g, str)]

        popularity: int | None = None
        raw_popularity = item.get("popularity")
        if isinstance(raw_popularity, int):
            popularity = raw_popularity

        results.append(
            ArtistCandidate(
                id=artist_id,
                name=name,
                followers_total=followers_total,
                genres=genres,
                popularity=popularity,
            )
        )
    return results


def _choose_candidate(
    spotify: tk.Spotify,
    query: str,
    candidates: list[ArtistCandidate],
    non_interactive: bool,
    unresolved: list[str],
) -> ArtistCandidate | None:
    if len(candidates) == 1:
        return candidates[0]

    query_norm = query.strip().casefold()
    exact = [c for c in candidates if c.name.strip().casefold() == query_norm]
    if len(exact) == 1:
        return exact[0]

    _hydrate_artist_candidates(spotify, candidates)

    # If there are multiple exact matches, choose the most popular (fallback: most followers).
    if len(exact) > 1:
        return _pick_best_candidate(exact)

    # Heuristic: if the top result is clearly more popular than #2, accept it automatically.
    top = candidates[0]
    second = candidates[1]
    if top.popularity is not None and second.popularity is not None:
        if top.popularity - second.popularity >= 15:
            return top
    if top.followers_total is not None and second.followers_total is not None and second.followers_total > 0:
        if top.followers_total >= second.followers_total * 10:
            return top

    if non_interactive:
        _handle_unresolved(
            query,
            non_interactive,
            unresolved,
            "Ambiguous artist name in non-interactive mode.",
        )
        return None

    chosen = _prompt_for_choice(query, candidates)
    if chosen is None:
        unresolved.append(query)
        return None
    return chosen


def _pick_best_candidate(candidates: list[ArtistCandidate]) -> ArtistCandidate:
    def sort_key(c: ArtistCandidate) -> tuple[int, int]:
        return (c.popularity or 0, c.followers_total or 0)

    return max(candidates, key=sort_key)


def _hydrate_artist_candidates(spotify: tk.Spotify, candidates: list[ArtistCandidate]) -> None:
    ids = [c.id for c in candidates if c.id]
    if not ids:
        return

    response = spotify.send(
        tk.Request(
            method="GET",
            url="artists",
            params={"ids": ",".join(ids)},
        )
    )
    if response.status_code != 200:
        logging.debug("Spotify artists hydrate failed: HTTP %s", response.status_code)
        return
    payload = response.content or {}
    if not isinstance(payload, dict):
        return
    artists = payload.get("artists")
    if not isinstance(artists, list):
        return

    by_id: dict[str, dict[str, object]] = {}
    for item in artists:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            by_id[item["id"]] = item

    for candidate in candidates:
        item = by_id.get(candidate.id)
        if not item:
            continue
        followers_total: int | None = None
        followers = item.get("followers")
        if isinstance(followers, dict):
            total = followers.get("total")
            if isinstance(total, int):
                followers_total = total

        genres: list[str] | None = None
        raw_genres = item.get("genres")
        if isinstance(raw_genres, list):
            genres = [g for g in raw_genres if isinstance(g, str)]

        popularity: int | None = None
        raw_popularity = item.get("popularity")
        if isinstance(raw_popularity, int):
            popularity = raw_popularity

        candidate.followers_total = followers_total
        candidate.genres = genres
        candidate.popularity = popularity


def _prompt_for_choice(query: str, candidates: list[ArtistCandidate]) -> ArtistCandidate | None:
    print(f"Ambiguous artist input '{query}'. Choose a match:", file=sys.stderr)
    for index, artist in enumerate(candidates, start=1):
        follower_text = (
            f"{artist.followers_total} followers"
            if artist.followers_total is not None
            else "followers n/a"
        )
        genres = artist.genres or []
        genre_text = ", ".join(genres[:2]) if genres else "genres n/a"
        popularity_text = f"popularity {artist.popularity}" if artist.popularity is not None else "popularity n/a"
        print(
            f"  {index}. {artist.name} ({follower_text}; {popularity_text}; {genre_text})",
            file=sys.stderr,
        )
    print("  0. Skip this artist", file=sys.stderr)

    while True:
        selected = input("Select number: ").strip()
        if selected.isdigit():
            selected_index = int(selected)
            if selected_index == 0:
                return None
            if 1 <= selected_index <= len(candidates):
                return candidates[selected_index - 1]
        print("Invalid selection. Enter one of the listed numbers.", file=sys.stderr)


def _load_cache(cache_path: Path) -> dict[str, str]:
    if not cache_path.exists():
        return {}
    try:
        payload: Any = json.loads(cache_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    cache: dict[str, str] = {}
    for key, value in payload.items():
        if isinstance(key, str) and isinstance(value, str):
            key_norm = key.strip().lower()
            value_norm = value.strip()
            if key_norm and value_norm:
                cache[key_norm] = value_norm
    return cache


def _save_cache(cache_path: Path, cache: dict[str, str]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")
