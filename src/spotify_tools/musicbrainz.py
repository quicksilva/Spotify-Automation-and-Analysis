from __future__ import annotations

import logging
from typing import Any

import httpx

from spotify_tools.resolve_spotify import RateLimiter

USER_AGENT = "spotify-tools/0.1.0 (https://github.com/spotify-tools)"
BASE_URL = "https://musicbrainz.org/ws/2"
MIN_SCORE = 90


def fetch_genres(
    artist_names: dict[str, str],
    client: httpx.Client | None = None,
) -> dict[str, list[str]]:
    """Look up genres (tags) for artists via the MusicBrainz API.

    Parameters
    ----------
    artist_names:
        Mapping of artist_id -> artist name.
    client:
        Optional httpx.Client for dependency injection (testing).

    Returns
    -------
    Mapping of artist_id -> list of genre/tag strings.
    Artists with no confident match are omitted from the result.
    """
    if not artist_names:
        return {}

    rate_limiter = RateLimiter(rps=1.0)
    result: dict[str, list[str]] = {}
    owns_client = client is None
    if owns_client:
        client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=10.0,
        )

    try:
        for artist_id, name in artist_names.items():
            tags = _lookup_artist_tags(client, name, rate_limiter)
            if tags:
                result[artist_id] = tags
    finally:
        if owns_client:
            client.close()

    return result


def _lookup_artist_tags(
    client: httpx.Client,
    name: str,
    rate_limiter: RateLimiter,
) -> list[str]:
    """Search MusicBrainz for an artist by name and return their tags.

    Returns an empty list if no confident match (score >= MIN_SCORE) is found.
    """
    rate_limiter.wait()
    try:
        response = client.get(
            f"{BASE_URL}/artist/",
            params={"query": name, "fmt": "json", "limit": 1},
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logging.warning("MusicBrainz lookup failed for %r: %s", name, exc)
        return []

    data: dict[str, Any] = response.json()
    artists = data.get("artists", [])
    if not artists:
        return []

    top = artists[0]
    score = top.get("score", 0)
    if score < MIN_SCORE:
        logging.debug(
            "MusicBrainz: low score %d for %r, skipping.", score, name,
        )
        return []

    raw_tags = top.get("tags", [])
    valid = [tag for tag in raw_tags if isinstance(tag, dict) and "name" in tag]
    valid.sort(key=lambda t: t.get("count", 0), reverse=True)
    return [tag["name"] for tag in valid]
