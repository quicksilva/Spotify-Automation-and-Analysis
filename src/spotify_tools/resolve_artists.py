from __future__ import annotations

import logging
import sys
from pathlib import Path

import tekore as tk

from spotify_tools.input_artists import parse_artist_identifier
from spotify_tools.resolve_batch import resolve_artists_batch
from spotify_tools.resolve_cache import load_cache, save_cache
from spotify_tools.resolve_models import (
    ArtistCandidate,
    BatchResolutionResult,
    ResolvedArtist,
    ResolvedMappingRow,
    ResolutionResult,
    ReviewRow,
)
from spotify_tools.resolve_policy import auto_pick_candidate, normalize_input
from spotify_tools.resolve_spotify import (
    get_artist_candidate_by_id,
    hydrate_artist_candidates,
    search_artist_candidates,
)


class ResolutionError(RuntimeError):
    pass


def resolve_artists(
    spotify: tk.Spotify,
    artist_inputs: list[str],
    cache_path: Path,
    non_interactive: bool,
    skip_unresolved: bool = False,
) -> ResolutionResult:
    cache = load_cache(cache_path)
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
                        genres=None,
                    )
                )
                continue
            _handle_unresolved(raw_input, non_interactive, skip_unresolved, unresolved, "Spotify artist ID not found.")
            continue

        cache_key = normalize_input(raw_input)
        cached_artist_id = cache.get(cache_key)
        if isinstance(cached_artist_id, str):
            artist = _get_artist(spotify, cached_artist_id)
            if artist:
                resolved.append(
                    ResolvedArtist(
                        input_value=raw_input,
                        artist_id=artist.id,
                        name=artist.name,
                        genres=None,
                    )
                )
                continue

        artist_candidates = search_artist_candidates(spotify, raw_input)
        if not artist_candidates:
            _handle_unresolved(raw_input, non_interactive, skip_unresolved, unresolved, "No artist search results.")
            continue

        chosen = _choose_candidate(
            spotify=spotify,
            query=raw_input,
            candidates=artist_candidates,
            non_interactive=non_interactive,
            skip_unresolved=skip_unresolved,
            unresolved=unresolved,
        )
        if chosen is None:
            continue

        resolved.append(
            ResolvedArtist(
                input_value=raw_input,
                artist_id=chosen.id,
                name=chosen.name,
                genres=chosen.genres,
            )
        )
        cache[cache_key] = chosen.id
        cache_updated = True

    if cache_updated:
        save_cache(cache_path, cache)

    return ResolutionResult(resolved=resolved, unresolved=unresolved)


def _handle_unresolved(
    raw_input: str,
    non_interactive: bool,
    skip_unresolved: bool,
    unresolved: list[str],
    reason: str,
) -> None:
    if non_interactive and not skip_unresolved:
        raise ResolutionError(f"Unable to resolve '{raw_input}': {reason}")
    logging.warning("Skipping unresolved artist '%s': %s", raw_input, reason)
    unresolved.append(raw_input)


def _get_artist(spotify: tk.Spotify, artist_id: str) -> ArtistCandidate | None:
    return get_artist_candidate_by_id(spotify, artist_id)


def _choose_candidate(
    spotify: tk.Spotify,
    query: str,
    candidates: list[ArtistCandidate],
    non_interactive: bool,
    skip_unresolved: bool,
    unresolved: list[str],
) -> ArtistCandidate | None:
    if len(candidates) == 1:
        return candidates[0]

    query_norm = normalize_input(query)
    hydrate_artist_candidates(spotify, candidates)
    picked = auto_pick_candidate(query_norm, candidates, popularity_gap=15, follower_ratio=10.0)
    if picked:
        return picked[0]

    if non_interactive:
        _handle_unresolved(
            query,
            non_interactive,
            skip_unresolved,
            unresolved,
            "Ambiguous artist name in non-interactive mode.",
        )
        return None

    chosen = _prompt_for_choice(query, candidates)
    if chosen is None:
        unresolved.append(query)
        return None
    return chosen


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
