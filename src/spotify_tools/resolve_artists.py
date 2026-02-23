from __future__ import annotations

import csv
import logging
import sys
from dataclasses import dataclass
import json
import time
from pathlib import Path
from typing import Any, Callable

import tekore as tk

from spotify_tools.input_artists import parse_artist_identifier, parse_artist_identifier_with_source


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


@_dataclass_compat(slots=True)
class ResolvedMappingRow:
    input_value: str
    input_norm: str
    artist_id: str
    artist_name: str
    source: str
    reason: str


@_dataclass_compat(slots=True)
class ReviewRow:
    query: str
    query_norm: str
    status: str
    candidate_rank: int | None
    candidate_id: str | None
    candidate_name: str | None
    followers_total: int | None
    popularity: int | None
    top_genres: list[str] | None


@_dataclass_compat(slots=True)
class BatchResolutionResult:
    resolved: list[ResolvedMappingRow]
    review: list[ReviewRow]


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

        cache_key = raw_input.strip().casefold()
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


def _get_artist_candidate_by_id(
    spotify: tk.Spotify,
    artist_id: str,
    send: Callable[[tk.Request], tk.Response] | None = None,
) -> ArtistCandidate | None:
    sender = send or spotify.send
    response = sender(tk.Request(method="GET", url=f"artists/{artist_id}"))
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
    limit: int = 5,
    rate_limiter: "_RateLimiter | None" = None,
    send: Callable[[tk.Request], tk.Response] | None = None,
) -> list[ArtistCandidate]:
    if rate_limiter is not None:
        rate_limiter.wait()
    sender = send or spotify.send
    response = sender(
        tk.Request(
            method="GET",
            url="search",
            params={
                "q": query,
                "type": "artist",
                "limit": limit,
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
            key_norm = key.strip().casefold()
            value_norm = value.strip()
            if key_norm and value_norm:
                cache[key_norm] = value_norm
    return cache


def _save_cache(cache_path: Path, cache: dict[str, str]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")


class _RateLimiter:
    def __init__(self, rps: float | None) -> None:
        if rps is None or rps <= 0:
            self._interval = 0.0
        else:
            self._interval = 1.0 / rps
        self._last = None

    def wait(self) -> None:
        if self._interval <= 0:
            return
        now = time.monotonic()
        if self._last is not None:
            elapsed = now - self._last
            if elapsed < self._interval:
                time.sleep(self._interval - elapsed)
        self._last = time.monotonic()


def _send_with_retry(
    spotify: tk.Spotify,
    request: tk.Request,
    max_retries: int = 3,
) -> tk.Response:
    response = spotify.send(request)
    attempts = 0
    while response.status_code == 429 and attempts < max_retries:
        delay = _retry_after_seconds(response)
        logging.warning("Spotify rate limit hit. Sleeping for %.2fs before retry.", delay)
        time.sleep(delay)
        attempts += 1
        response = spotify.send(request)
    return response


def _retry_after_seconds(response: tk.Response) -> float:
    headers = getattr(response, "headers", None)
    if isinstance(headers, dict):
        raw_value = headers.get("Retry-After") or headers.get("retry-after")
        if isinstance(raw_value, (int, float)):
            return float(raw_value)
        if isinstance(raw_value, str):
            try:
                return float(raw_value.strip())
            except ValueError:
                return 1.0
    return 1.0


def _normalize_input(value: str) -> str:
    return value.strip().casefold()


def _load_review_choices(review_path: Path) -> dict[str, str]:
    if not review_path.exists():
        raise ValueError(f"Review file not found: {review_path}")
    with review_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return {}
        chosen: dict[str, str] = {}
        duplicates: set[str] = set()
        for row in reader:
            query_norm = _normalize_input(row.get("query_norm") or row.get("query") or "")
            if not query_norm:
                continue
            chosen_value = (row.get("chosen") or "").strip()
            if chosen_value != "1":
                continue
            candidate_id = (row.get("candidate_id") or "").strip()
            if not candidate_id:
                raise ValueError(
                    f"Review file missing candidate_id for chosen row (query_norm={query_norm})."
                )
            if query_norm in chosen:
                duplicates.add(query_norm)
            else:
                chosen[query_norm] = candidate_id
        if duplicates:
            duplicates_list = ", ".join(sorted(duplicates))
            raise ValueError(f"Review file has multiple chosen rows for: {duplicates_list}")
    return chosen


def _hydrate_artist_candidates_bulk(
    spotify: tk.Spotify,
    candidates_by_query: dict[str, list[ArtistCandidate]],
    send: Callable[[tk.Request], tk.Response],
) -> None:
    by_id: dict[str, list[ArtistCandidate]] = {}
    for candidates in candidates_by_query.values():
        for candidate in candidates:
            if candidate.id:
                by_id.setdefault(candidate.id, []).append(candidate)

    ids = list(by_id.keys())
    if not ids:
        return

    for start in range(0, len(ids), 50):
        chunk = ids[start : start + 50]
        response = send(
            tk.Request(
                method="GET",
                url="artists",
                params={"ids": ",".join(chunk)},
            )
        )
        if response.status_code != 200:
            logging.debug("Spotify artists hydrate failed: HTTP %s", response.status_code)
            continue
        payload = response.content or {}
        if not isinstance(payload, dict):
            continue
        artists = payload.get("artists")
        if not isinstance(artists, list):
            continue

        for item in artists:
            if not isinstance(item, dict):
                continue
            artist_id = item.get("id")
            if not isinstance(artist_id, str):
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

            for candidate in by_id.get(artist_id, []):
                candidate.followers_total = followers_total
                candidate.genres = genres
                candidate.popularity = popularity


def resolve_artists_batch(
    spotify: tk.Spotify,
    artist_inputs: list[str],
    cache_path: Path,
    review_in_path: Path | None,
    max_candidates: int = 5,
    search_rps: float = 5.0,
    auto_popularity_gap: int = 15,
    auto_follower_ratio: float = 10.0,
) -> BatchResolutionResult:
    if max_candidates < 1:
        raise ValueError("--max-candidates must be at least 1.")
    if search_rps < 0:
        raise ValueError("--search-rps cannot be negative.")
    if auto_popularity_gap < 0:
        raise ValueError("--auto-popularity-gap cannot be negative.")
    if auto_follower_ratio < 0:
        raise ValueError("--auto-follower-ratio cannot be negative.")

    review_choices = _load_review_choices(review_in_path) if review_in_path else {}
    cache = _load_cache(cache_path)
    cache_updated = False

    input_norms: list[str] = []
    resolved_by_index: list[ResolvedMappingRow | None] = [None] * len(artist_inputs)
    pending_queries: dict[str, list[int]] = {}
    query_display: dict[str, str] = {}
    query_order: list[str] = []
    review_rows: list[ReviewRow] = []
    reviewed_norms: set[str] = set()

    artist_by_id: dict[str, ArtistCandidate | None] = {}

    def send_with_retry(request: tk.Request) -> tk.Response:
        return _send_with_retry(spotify, request)

    def get_artist_by_id(artist_id: str) -> ArtistCandidate | None:
        if artist_id in artist_by_id:
            return artist_by_id[artist_id]
        artist = _get_artist_candidate_by_id(spotify, artist_id, send=send_with_retry)
        artist_by_id[artist_id] = artist
        return artist

    def add_unresolved_review(query_norm: str, query: str) -> None:
        if query_norm in reviewed_norms:
            return
        review_rows.append(
            ReviewRow(
                query=query,
                query_norm=query_norm,
                status="unresolved",
                candidate_rank=None,
                candidate_id=None,
                candidate_name=None,
                followers_total=None,
                popularity=None,
                top_genres=None,
            )
        )
        reviewed_norms.add(query_norm)

    def add_ambiguous_review(query_norm: str, query: str, candidates: list[ArtistCandidate]) -> None:
        if query_norm in reviewed_norms:
            return
        for index, candidate in enumerate(candidates, start=1):
            review_rows.append(
                ReviewRow(
                    query=query,
                    query_norm=query_norm,
                    status="ambiguous",
                    candidate_rank=index,
                    candidate_id=candidate.id,
                    candidate_name=candidate.name,
                    followers_total=candidate.followers_total,
                    popularity=candidate.popularity,
                    top_genres=candidate.genres,
                )
            )
        reviewed_norms.add(query_norm)

    def assign_resolution(
        query_norm: str,
        artist: ArtistCandidate,
        source: str,
        reason: str,
    ) -> None:
        nonlocal cache_updated
        indices = pending_queries.get(query_norm, [])
        for idx in indices:
            resolved_by_index[idx] = ResolvedMappingRow(
                input_value=artist_inputs[idx],
                input_norm=input_norms[idx],
                artist_id=artist.id,
                artist_name=artist.name,
                source=source,
                reason=reason,
            )
        if indices:
            pending_queries.pop(query_norm, None)
        if source in {"review_in", "auto"}:
            if cache.get(query_norm) != artist.id:
                cache[query_norm] = artist.id
                cache_updated = True

    for idx, raw_input in enumerate(artist_inputs):
        input_norm = _normalize_input(raw_input)
        input_norms.append(input_norm)
        parsed = parse_artist_identifier_with_source(raw_input)
        if parsed:
            artist_id, source = parsed
            artist = get_artist_by_id(artist_id)
            if artist:
                resolved_by_index[idx] = ResolvedMappingRow(
                    input_value=raw_input,
                    input_norm=input_norm,
                    artist_id=artist.id,
                    artist_name=artist.name,
                    source=source,
                    reason="explicit_identifier",
                )
            else:
                add_unresolved_review(input_norm, raw_input)
            continue

        if input_norm not in pending_queries:
            pending_queries[input_norm] = []
            query_display[input_norm] = raw_input
            query_order.append(input_norm)
        pending_queries[input_norm].append(idx)

    for query_norm in list(pending_queries.keys()):
        chosen_id = review_choices.get(query_norm)
        if not chosen_id:
            continue
        artist = get_artist_by_id(chosen_id)
        if artist:
            assign_resolution(query_norm, artist, source="review_in", reason="review_in")
        else:
            logging.warning("Review choice for %r not found (artist_id=%s).", query_norm, chosen_id)

    for query_norm in list(pending_queries.keys()):
        cached_artist_id = cache.get(query_norm)
        if not cached_artist_id:
            continue
        artist = get_artist_by_id(cached_artist_id)
        if artist:
            assign_resolution(query_norm, artist, source="cache", reason="cache_hit")

    limiter = _RateLimiter(search_rps)
    ambiguous_candidates: dict[str, list[ArtistCandidate]] = {}

    for query_norm in query_order:
        if query_norm not in pending_queries:
            continue
        query = query_display[query_norm]
        candidates = _search_artist_candidates(
            spotify,
            query,
            limit=max_candidates,
            rate_limiter=limiter,
            send=send_with_retry,
        )
        if not candidates:
            add_unresolved_review(query_norm, query)
            pending_queries.pop(query_norm, None)
            continue
        if len(candidates) == 1:
            assign_resolution(query_norm, candidates[0], source="auto", reason="single_candidate")
            continue
        ambiguous_candidates[query_norm] = candidates

    if ambiguous_candidates:
        _hydrate_artist_candidates_bulk(spotify, ambiguous_candidates, send_with_retry)

    for query_norm, candidates in ambiguous_candidates.items():
        if query_norm not in pending_queries:
            continue
        query = query_display[query_norm]
        if not candidates:
            add_unresolved_review(query_norm, query)
            pending_queries.pop(query_norm, None)
            continue

        exact = [c for c in candidates if _normalize_input(c.name) == query_norm]
        if len(exact) == 1:
            assign_resolution(query_norm, exact[0], source="auto", reason="exact_match")
            continue
        if len(exact) > 1:
            chosen = _pick_best_candidate(exact)
            assign_resolution(query_norm, chosen, source="auto", reason="exact_match_best")
            continue

        if len(candidates) >= 2:
            top = candidates[0]
            second = candidates[1]
            if top.popularity is not None and second.popularity is not None:
                if top.popularity - second.popularity >= auto_popularity_gap:
                    assign_resolution(query_norm, top, source="auto", reason="popularity_gap")
                    continue
            if (
                top.followers_total is not None
                and second.followers_total is not None
                and second.followers_total > 0
            ):
                if top.followers_total >= second.followers_total * auto_follower_ratio:
                    assign_resolution(query_norm, top, source="auto", reason="followers_ratio")
                    continue

        add_ambiguous_review(query_norm, query, candidates)
        pending_queries.pop(query_norm, None)

    if cache_updated:
        _save_cache(cache_path, cache)

    resolved_rows = [row for row in resolved_by_index if row is not None]
    return BatchResolutionResult(resolved=resolved_rows, review=review_rows)
