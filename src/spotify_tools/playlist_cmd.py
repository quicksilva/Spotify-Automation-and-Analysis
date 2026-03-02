from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import tekore as tk

from spotify_tools.input_artists import expand_artist_inputs, load_artist_inputs
from spotify_tools.resolve_artists import resolve_artists
from spotify_tools.spotify_api import (
    add_tracks_to_playlist,
    create_playlist,
    fetch_top_tracks,
    get_current_user_id,
    send_with_retry,
)


def run_playlist(
    spotify: tk.Spotify,
    artists_file: str,
    artist_cache_path: Path,
    top_tracks_cache_path: Path,
    market: str,
    playlist_name: str = "Artist Top 5 Mix",
    playlist_description: str | None = None,
    tracks_per_artist: int = 5,
    dry_run: bool = False,
    non_interactive: bool = False,
    skip_unresolved: bool = False,
    refresh_tracks: bool = False,
) -> dict[str, Any]:
    # 1. Load & expand inputs
    raw_inputs = load_artist_inputs(artists_file)
    if not raw_inputs:
        raise ValueError("No artists found in the provided artists file.")

    search_inputs, original_map = expand_artist_inputs(raw_inputs)

    # 2. Resolve artists
    resolution = resolve_artists(
        spotify=spotify,
        artist_inputs=search_inputs,
        cache_path=artist_cache_path,
        non_interactive=non_interactive,
        skip_unresolved=skip_unresolved,
    )

    resolved = resolution.resolved
    total = len(resolved)

    # Map unresolved search names back to original names, deduplicating
    seen_unresolved: set[str] = set()
    unresolved: list[str] = []
    for name in resolution.unresolved:
        original = original_map.get(name, name)
        if original not in seen_unresolved:
            seen_unresolved.add(original)
            unresolved.append(original)

    # 3. Load top tracks cache
    cache = _load_top_tracks_cache(top_tracks_cache_path) if not refresh_tracks else {}

    # 4. Fetch top tracks per artist
    def _send(request: tk.Request) -> tk.Response:
        return send_with_retry(spotify, request)

    for i, artist in enumerate(resolved, 1):
        cache_key = f"{artist.artist_id}:{market}"
        if cache_key in cache and not refresh_tracks:
            logging.info(
                "Using cached top tracks for %s (%d/%d).",
                artist.name, i, total,
            )
            continue
        logging.info("Fetching top tracks for %s (%d/%d)...", artist.name, i, total)
        tracks = fetch_top_tracks(spotify, artist.artist_id, market, send=_send)
        cache[cache_key] = {
            "artist_name": artist.name,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "tracks": tracks,
        }

    # 5. Save top tracks cache
    _save_top_tracks_cache(top_tracks_cache_path, cache)

    # 6. Filter + de-dupe with backfill
    seen_track_ids: set[str] = set()
    all_added_track_ids: list[str] = []
    duplicate_track_ids: list[str] = []
    unavailable_in_market: list[str] = []
    per_artist: list[dict[str, Any]] = []

    for artist in resolved:
        cache_key = f"{artist.artist_id}:{market}"
        entry = cache.get(cache_key)
        raw_tracks = entry["tracks"] if entry else []

        # Filter by market availability
        available_tracks: list[dict[str, Any]] = []
        for t in raw_tracks:
            markets = t.get("available_markets", [])
            if market in markets:
                available_tracks.append(t)
            else:
                unavailable_in_market.append(t["id"])

        # Original top N (before de-dupe) for reference in output
        top_n_ids = [t["id"] for t in available_tracks[:tracks_per_artist]]

        # Walk all available tracks, add non-duplicates until we hit the target
        artist_added: list[str] = []
        for t in available_tracks:
            if len(artist_added) >= tracks_per_artist:
                break
            track_id = t["id"]
            if track_id in seen_track_ids:
                duplicate_track_ids.append(track_id)
            else:
                seen_track_ids.add(track_id)
                all_added_track_ids.append(track_id)
                artist_added.append(track_id)

        per_artist.append({
            "artist_id": artist.artist_id,
            "name": artist.name,
            "top_track_ids": top_n_ids,
            "added_track_ids": artist_added,
        })

    # 7. Prompt for visibility
    public = False
    if not dry_run and not non_interactive:
        public = _prompt_visibility()

    # 8. Create playlist
    playlist_info: dict[str, Any] | None = None
    if dry_run:
        logging.info("Dry run — skipping playlist creation and track addition.")
    else:
        user_id = get_current_user_id(spotify, send=_send)

        if playlist_description is None:
            artist_count = len(resolved)
            playlist_description = (
                f"Top {tracks_per_artist} tracks from {artist_count} artists"
                " \u2014 generated by spotify-tools"
            )

        result = create_playlist(
            spotify, user_id, playlist_name, public, playlist_description, send=_send
        )
        if result is None:
            raise RuntimeError("Failed to create playlist on Spotify.")

        playlist_info = {
            "id": result["id"],
            "name": playlist_name,
            "public": public,
            "url": result["url"],
        }

        # 9. Add tracks
        track_uris = [f"spotify:track:{tid}" for tid in all_added_track_ids]
        if track_uris:
            ok = add_tracks_to_playlist(spotify, result["id"], track_uris, send=_send)
            if not ok:
                logging.warning("Some track batches failed to add. Check output for details.")

    # 10. Build and return output dict
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "market": market,
        "playlist": playlist_info,
        "added_track_ids": all_added_track_ids,
        "skipped": {
            "duplicate_track_ids": duplicate_track_ids,
            "unavailable_in_market": unavailable_in_market,
        },
        "per_artist": per_artist,
        "unresolved": unresolved,
    }


def _prompt_visibility() -> bool:
    """Ask user: public or private? Returns True for public."""
    print("Playlist visibility:", file=sys.stderr)
    print("  1. Private (default)", file=sys.stderr)
    print("  2. Public", file=sys.stderr)
    while True:
        choice = input("Select [1]: ").strip()
        if choice in ("", "1"):
            return False
        if choice == "2":
            return True
        print("Invalid selection. Enter 1 or 2.", file=sys.stderr)


def _load_top_tracks_cache(path: Path) -> dict[str, Any]:
    """Load the top tracks cache JSON. Returns empty dict if missing/corrupt."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (json.JSONDecodeError, OSError) as exc:
        logging.warning("Could not load top tracks cache: %s", exc)
    return {}


def _save_top_tracks_cache(path: Path, cache: dict[str, Any]) -> None:
    """Write the top tracks cache JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(cache, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
