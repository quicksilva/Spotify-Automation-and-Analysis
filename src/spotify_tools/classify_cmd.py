from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import tekore as tk

from spotify_tools.input_artists import load_artist_inputs
from spotify_tools.resolve_artists import resolve_artists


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
        artist = spotify.artist(item.artist_id)
        genres = list(getattr(artist, "genres", []) or [])
        artist_rows.append(
            {
                "input": item.input_value,
                "artist_id": item.artist_id,
                "name": artist.name,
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
