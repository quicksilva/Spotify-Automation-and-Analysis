from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import tekore as tk

from spotify_tools.input_artists import load_artist_inputs
from spotify_tools.resolve_artists import resolve_artists


def _fetch_artist(spotify: tk.Spotify, artist_id: str):
    try:
        return spotify.artist(artist_id)
    except Exception as exc:
        exc_name = exc.__class__.__name__
        message = str(exc).strip()
        detail = f"{exc_name}: {message}" if message else exc_name
        raise RuntimeError(f"Spotify artist lookup failed for id={artist_id} ({detail})") from exc


def _extract_artist_name(artist, artist_id: str) -> str:
    name_value = getattr(artist, "name", None)
    if isinstance(name_value, str) and name_value.strip():
        return name_value.strip()
    return artist_id


def _extract_artist_genres(artist) -> list[str]:
    raw_genres = getattr(artist, "genres", None)
    return [g for g in raw_genres if isinstance(g, str)] if isinstance(raw_genres, list) else []


def _fetch_artist_name_and_genres(spotify: tk.Spotify, artist_id: str) -> tuple[str, list[str]]:
    artist = _fetch_artist(spotify, artist_id)
    return _extract_artist_name(artist, artist_id), _extract_artist_genres(artist)


def run_classify(
    spotify: tk.Spotify,
    artists_file: str,
    artist_cache_path: Path,
    market: str,
    non_interactive: bool,
) -> dict[str, Any]:
    artist_inputs = load_artist_inputs(artists_file)
    if not artist_inputs:
        raise ValueError("No artists found in the provided artists file.")

    resolution = resolve_artists(
        spotify=spotify,
        artist_inputs=artist_inputs,
        cache_path=artist_cache_path,
        non_interactive=non_interactive,
    )

    artist_rows: list[dict[str, Any]] = []
    for item in resolution.resolved:
        name, genres = _fetch_artist_name_and_genres(spotify, item.artist_id)
        artist_rows.append(
            {
                "input": item.input_value,
                "artist_id": item.artist_id,
                "name": name,
                "genre": genres[0] if genres else "unknown",
                "spotify_genres": genres,
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "market": market,
        "artists": artist_rows,
        "unresolved": resolution.unresolved,
    }
