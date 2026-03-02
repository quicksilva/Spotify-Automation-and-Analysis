from __future__ import annotations

import logging
import time
from typing import Callable

import tekore as tk

from spotify_tools.resolve_models import ArtistCandidate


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


def get_artist_candidate_by_id(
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


def search_artist_candidates(
    spotify: tk.Spotify,
    query: str,
    limit: int = 5,
    rate_limiter: RateLimiter | None = None,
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


def hydrate_artist_candidates(
    spotify: tk.Spotify,
    candidates: list[ArtistCandidate],
    send: Callable[[tk.Request], tk.Response] | None = None,
) -> None:
    ids = [c.id for c in candidates if c.id]
    if not ids:
        return

    sender = send or spotify.send
    response = sender(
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


def hydrate_artist_candidates_bulk(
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
