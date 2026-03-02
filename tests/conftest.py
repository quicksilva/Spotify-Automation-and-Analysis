from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import pytest


@dataclass
class FakeResponse:
    status_code: int
    content: object | None = None
    headers: dict[str, str] | None = None


class FakeSpotify:
    def __init__(self) -> None:
        self.search_results: dict[str, list[dict[str, object]]] = {}
        self.artists_by_id: dict[str, dict[str, object]] = {}
        self.search_calls = 0
        self.artist_calls = 0
        self.artists_bulk_calls = 0

    def send(self, request):  # type: ignore[no-untyped-def]
        url = getattr(request, "url", "")
        if url == "search":
            self.search_calls += 1
            params = getattr(request, "params", {}) or {}
            query = params.get("q", "")
            items = self.search_results.get(query, [])
            return FakeResponse(200, {"artists": {"items": items}})
        if url == "artists":
            self.artists_bulk_calls += 1
            params = getattr(request, "params", {}) or {}
            raw_ids = params.get("ids", "")
            ids = [value for value in raw_ids.split(",") if value]
            artists = [self.artists_by_id[artist_id] for artist_id in ids if artist_id in self.artists_by_id]
            return FakeResponse(200, {"artists": artists})
        if url.startswith("artists/"):
            self.artist_calls += 1
            artist_id = url.split("/", 1)[1]
            artist = self.artists_by_id.get(artist_id)
            if not artist:
                return FakeResponse(404, {})
            return FakeResponse(200, artist)
        return FakeResponse(404, {})


@pytest.fixture
def fake_spotify() -> FakeSpotify:
    return FakeSpotify()


@pytest.fixture
def tmp_cache_path(tmp_path: Path) -> Path:
    return tmp_path / "artist_cache.json"


@pytest.fixture
def write_review_csv():
    def _write(path: Path, rows: list[dict[str, object]]) -> None:
        fieldnames = ["query", "query_norm", "candidate_id", "chosen"]
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)

    return _write
