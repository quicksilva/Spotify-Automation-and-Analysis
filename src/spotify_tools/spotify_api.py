from __future__ import annotations

import logging
import time
from typing import Any, Callable

import tekore as tk


class RateLimiter:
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


def send_with_retry(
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


def fetch_top_tracks(
    spotify: tk.Spotify,
    artist_id: str,
    market: str,
    send: Callable[[tk.Request], tk.Response] | None = None,
) -> list[dict[str, Any]]:
    """GET /artists/{id}/top-tracks?market={market}

    Returns list of track dicts: {id, name, uri, available_markets, artists: [{id, name}]}.
    Returns empty list on failure.
    """
    sender = send or spotify.send
    response = sender(
        tk.Request(
            method="GET",
            url=f"artists/{artist_id}/top-tracks",
            params={"market": market},
        )
    )
    if response.status_code != 200:
        logging.warning(
            "Spotify top-tracks failed for artist_id=%s: HTTP %s",
            artist_id,
            response.status_code,
        )
        return []
    payload = response.content or {}
    if not isinstance(payload, dict):
        return []
    tracks = payload.get("tracks")
    if not isinstance(tracks, list):
        return []

    results: list[dict[str, Any]] = []
    for item in tracks:
        if not isinstance(item, dict):
            continue
        track_id = item.get("id")
        track_name = item.get("name")
        track_uri = item.get("uri")
        if not isinstance(track_id, str) or not isinstance(track_name, str):
            continue

        available_markets: list[str] = []
        raw_markets = item.get("available_markets")
        if isinstance(raw_markets, list):
            available_markets = [m for m in raw_markets if isinstance(m, str)]

        artists: list[dict[str, str]] = []
        raw_artists = item.get("artists")
        if isinstance(raw_artists, list):
            for a in raw_artists:
                if isinstance(a, dict):
                    aid = a.get("id")
                    aname = a.get("name")
                    if isinstance(aid, str) and isinstance(aname, str):
                        artists.append({"id": aid, "name": aname})

        results.append(
            {
                "id": track_id,
                "name": track_name,
                "uri": track_uri if isinstance(track_uri, str) else f"spotify:track:{track_id}",
                "available_markets": available_markets,
                "artists": artists,
            }
        )
    return results


def get_current_user_id(
    spotify: tk.Spotify,
    send: Callable[[tk.Request], tk.Response] | None = None,
) -> str:
    """GET /me → user ID."""
    sender = send or spotify.send
    response = sender(tk.Request(method="GET", url="me"))
    if response.status_code != 200:
        raise RuntimeError(f"Failed to get current user: HTTP {response.status_code}")
    payload = response.content or {}
    if not isinstance(payload, dict):
        raise RuntimeError("Failed to get current user: unexpected response format.")
    user_id = payload.get("id")
    if not isinstance(user_id, str):
        raise RuntimeError("Failed to get current user: missing user ID in response.")
    return user_id


def create_playlist(
    spotify: tk.Spotify,
    user_id: str,
    name: str,
    public: bool,
    description: str = "",
    send: Callable[[tk.Request], tk.Response] | None = None,
) -> dict[str, str] | None:
    """POST /users/{user_id}/playlists

    Returns {"id": "...", "url": "..."} on success, None on failure.
    """
    sender = send or spotify.send
    response = sender(
        tk.Request(
            method="POST",
            url=f"users/{user_id}/playlists",
            content={
                "name": name,
                "public": public,
                "description": description,
            },
        )
    )
    if response.status_code not in (200, 201):
        logging.error("Failed to create playlist: HTTP %s", response.status_code)
        return None
    payload = response.content or {}
    if not isinstance(payload, dict):
        return None
    playlist_id = payload.get("id")
    if not isinstance(playlist_id, str):
        return None

    external_urls = payload.get("external_urls")
    url = ""
    if isinstance(external_urls, dict):
        spotify_url = external_urls.get("spotify")
        if isinstance(spotify_url, str):
            url = spotify_url

    return {"id": playlist_id, "url": url}


def add_tracks_to_playlist(
    spotify: tk.Spotify,
    playlist_id: str,
    track_uris: list[str],
    send: Callable[[tk.Request], tk.Response] | None = None,
) -> bool:
    """POST /playlists/{playlist_id}/tracks (batched in chunks of 100).

    Returns True if all batches succeed, False on partial failure.
    """
    if not track_uris:
        return True

    sender = send or spotify.send
    all_ok = True
    for start in range(0, len(track_uris), 100):
        chunk = track_uris[start : start + 100]
        response = sender(
            tk.Request(
                method="POST",
                url=f"playlists/{playlist_id}/tracks",
                content={"uris": chunk},
            )
        )
        if response.status_code not in (200, 201):
            logging.warning(
                "Failed to add tracks batch %d-%d to playlist %s: HTTP %s",
                start,
                start + len(chunk),
                playlist_id,
                response.status_code,
            )
            all_ok = False
    return all_ok
