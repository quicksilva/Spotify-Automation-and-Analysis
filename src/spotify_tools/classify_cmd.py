from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import tekore as tk

from spotify_tools.input_artists import expand_artist_inputs, load_artist_inputs
from spotify_tools.musicbrainz import fetch_genres as mb_fetch_genres
from spotify_tools.resolve_artists import resolve_artists
from spotify_tools.resolve_models import ResolvedArtist

# Tags too broad or non-genre to use as the primary genre label
_GENERIC_TAGS = frozenset(
    {
        "electronic",
        "dance and electronica",
        "seen live",
        "best of",
        "many names",
    }
)


def _pick_genre(genres: list[str]) -> str:
    """Return the first specific genre, skipping overly generic tags.

    Falls back to the top tag by count (genres[0]) if all are generic,
    and to 'unknown' only when the list is empty.
    """
    for g in genres:
        if g not in _GENERIC_TAGS:
            return g
    return genres[0] if genres else "unknown"


def run_classify(
    spotify: tk.Spotify,
    artists_file: str,
    artist_cache_path: Path,
    market: str,
    non_interactive: bool,
    skip_unresolved: bool = False,
) -> dict[str, Any]:
    raw_inputs = load_artist_inputs(artists_file)
    if not raw_inputs:
        raise ValueError("No artists found in the provided artists file.")

    search_inputs, original_map = expand_artist_inputs(raw_inputs)

    resolution = resolve_artists(
        spotify=spotify,
        artist_inputs=search_inputs,
        cache_path=artist_cache_path,
        non_interactive=non_interactive,
        skip_unresolved=skip_unresolved,
    )

    # Collect artists that still need genres (will be all of them currently,
    # since Spotify PKCE no longer returns genre data).
    needs_genres: dict[str, str] = {}
    for item in resolution.resolved:
        if item.genres is None:
            needs_genres[item.artist_id] = item.name

    # Fetch genres from MusicBrainz for artists missing them
    genre_map: dict[str, list[str]] = {}
    if needs_genres:
        logging.info(
            "Fetching genres from MusicBrainz for %d artist(s).",
            len(needs_genres),
        )
        genre_map = mb_fetch_genres(needs_genres)

    artist_rows: list[dict[str, Any]] = []
    for item in resolution.resolved:
        genres = item.genres if item.genres is not None else genre_map.get(item.artist_id, [])
        original_input = original_map.get(item.input_value, item.input_value)
        artist_rows.append(
            {
                "input": original_input,
                "artist_id": item.artist_id,
                "name": item.name,
                "genre": _pick_genre(genres),
                "genres": genres,
            }
        )

    # Map unresolved search names back to original festival names, deduplicating
    seen: set[str] = set()
    unresolved: list[str] = []
    for name in resolution.unresolved:
        original = original_map.get(name, name)
        if original not in seen:
            seen.add(original)
            unresolved.append(original)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "market": market,
        "artists": artist_rows,
        "unresolved": unresolved,
    }
