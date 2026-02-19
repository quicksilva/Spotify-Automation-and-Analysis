from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import Any

import tekore as tk

from spotify_tools.input_artists import parse_artist_identifier


class ResolutionError(RuntimeError):
    pass


@dataclass(slots=True)
class ResolvedArtist:
    input_value: str
    artist_id: str
    name: str


@dataclass(slots=True)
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

        chosen = artist_candidates[0]
        if len(artist_candidates) > 1:
            if non_interactive:
                _handle_unresolved(
                    raw_input,
                    non_interactive,
                    unresolved,
                    "Ambiguous artist name in non-interactive mode.",
                )
                continue
            chosen = _prompt_for_choice(raw_input, artist_candidates)
            if chosen is None:
                unresolved.append(raw_input)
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


def _get_artist(spotify: tk.Spotify, artist_id: str) -> tk.model.FullArtist | None:
    try:
        return spotify.artist(artist_id)
    except Exception:
        return None


def _search_artist_candidates(
    spotify: tk.Spotify,
    query: str,
) -> list[tk.model.FullArtist]:
    try:
        artists_page, = spotify.search(query, ("artist",), limit=5)
    except Exception:
        return []
    return [artist for artist in artists_page.items if artist.id and artist.name]


def _prompt_for_choice(query: str, candidates: list[tk.model.FullArtist]) -> tk.model.FullArtist | None:
    print(f"Ambiguous artist input '{query}'. Choose a match:", file=sys.stderr)
    for index, artist in enumerate(candidates, start=1):
        followers = getattr(getattr(artist, "followers", None), "total", None)
        follower_text = f"{followers} followers" if followers is not None else "followers n/a"
        genres = getattr(artist, "genres", None) or []
        genre_text = ", ".join(genres[:2]) if genres else "genres n/a"
        print(f"  {index}. {artist.name} ({follower_text}; {genre_text})", file=sys.stderr)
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
