from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from spotify_tools.playlist_cmd import run_playlist


@dataclass
class FakeResponse:
    status_code: int
    content: object | None = None
    headers: dict[str, str] | None = None


def _artist_payload(
    artist_id: str,
    name: str,
    popularity: int | None = None,
    followers: int | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {"id": artist_id, "name": name}
    if popularity is not None:
        payload["popularity"] = popularity
    if followers is not None:
        payload["followers"] = {"total": followers}
    return payload


def _track(
    track_id: str,
    name: str,
    markets: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": track_id,
        "name": name,
        "uri": f"spotify:track:{track_id}",
        "available_markets": markets if markets is not None else ["US"],
        "artists": [],
    }


def _write_artists_file(path: Path, names: list[str]) -> str:
    file_path = path / "artists.txt"
    file_path.write_text("\n".join(names) + "\n", encoding="utf-8")
    return str(file_path)


def _setup_artist(
    fake_spotify,
    artist_id: str,
    name: str,
    tracks: list[dict[str, Any]],
) -> None:
    """Register an artist + top tracks in the fake spotify."""
    fake_spotify.artists_by_id[artist_id] = _artist_payload(artist_id, name)
    fake_spotify.search_results[name] = [{"id": artist_id, "name": name}]
    fake_spotify._top_tracks[artist_id] = tracks


class FakePlaylistSpotify:
    """Extended FakeSpotify that supports top-tracks, /me, playlist creation, and track addition."""

    def __init__(self) -> None:
        self.search_results: dict[str, list[dict[str, object]]] = {}
        self.artists_by_id: dict[str, dict[str, object]] = {}
        self._top_tracks: dict[str, list[dict[str, Any]]] = {}
        self._user_id: str = "test_user"
        self._created_playlists: list[dict[str, Any]] = []
        self._added_tracks: list[list[str]] = []
        self.search_calls = 0
        self.top_tracks_calls = 0

    def send(self, request):  # type: ignore[no-untyped-def]
        url = getattr(request, "url", "")
        method = getattr(request, "method", "GET")
        params = getattr(request, "params", {}) or {}

        if url == "me":
            return FakeResponse(200, {"id": self._user_id})

        if url == "search":
            self.search_calls += 1
            query = params.get("q", "")
            items = self.search_results.get(query, [])
            return FakeResponse(200, {"artists": {"items": items}})

        if url == "artists":
            raw_ids = params.get("ids", "")
            ids = [v for v in raw_ids.split(",") if v]
            artists = [self.artists_by_id[aid] for aid in ids if aid in self.artists_by_id]
            return FakeResponse(200, {"artists": artists})

        if url.startswith("artists/") and url.endswith("/top-tracks"):
            self.top_tracks_calls += 1
            artist_id = url.split("/")[1]
            tracks = self._top_tracks.get(artist_id, [])
            return FakeResponse(200, {"tracks": tracks})

        if url.startswith("artists/"):
            artist_id = url.split("/", 1)[1]
            artist = self.artists_by_id.get(artist_id)
            if not artist:
                return FakeResponse(404, {})
            return FakeResponse(200, artist)

        if url.startswith("users/") and method == "POST":
            content = getattr(request, "content", {}) or {}
            playlist_id = "pl_" + str(len(self._created_playlists))
            self._created_playlists.append(content)
            return FakeResponse(
                201,
                {
                    "id": playlist_id,
                    "external_urls": {"spotify": f"https://open.spotify.com/playlist/{playlist_id}"},
                },
            )

        if url.startswith("playlists/") and url.endswith("/tracks"):
            content = getattr(request, "content", {}) or {}
            self._added_tracks.append(content.get("uris", []))
            return FakeResponse(201, {"snapshot_id": "snap1"})

        return FakeResponse(404, {})


@pytest.fixture
def playlist_spotify() -> FakePlaylistSpotify:
    return FakePlaylistSpotify()


@pytest.fixture
def cache_path(tmp_path: Path) -> Path:
    return tmp_path / "artist_cache.json"


@pytest.fixture
def top_tracks_cache_path(tmp_path: Path) -> Path:
    return tmp_path / "top_tracks_cache.json"


def _run(
    playlist_spotify: FakePlaylistSpotify,
    tmp_path: Path,
    cache_path: Path,
    top_tracks_cache_path: Path,
    artist_names: list[str] | None = None,
    tracks_per_artist: int = 5,
    dry_run: bool = True,
    refresh_tracks: bool = False,
    playlist_description: str | None = None,
) -> dict[str, Any]:
    names = artist_names or []
    artists_file = _write_artists_file(tmp_path, names)
    return run_playlist(
        spotify=playlist_spotify,
        artists_file=artists_file,
        artist_cache_path=cache_path,
        top_tracks_cache_path=top_tracks_cache_path,
        market="US",
        playlist_name="Test Mix",
        playlist_description=playlist_description,
        tracks_per_artist=tracks_per_artist,
        dry_run=dry_run,
        non_interactive=True,
        skip_unresolved=True,
        refresh_tracks=refresh_tracks,
    )


# --- Tests ---


def test_dedupe_removes_duplicates(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """Overlapping tracks between artists → added_track_ids are unique, duplicates captured."""
    shared_track = _track("t_shared", "Shared Song")
    _setup_artist(playlist_spotify, "a1", "Artist1", [
        _track("t1", "Song1"), shared_track, _track("t2", "Song2"),
    ])
    _setup_artist(playlist_spotify, "a2", "Artist2", [
        shared_track, _track("t3", "Song3"), _track("t4", "Song4"),
    ])

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1", "Artist2"], tracks_per_artist=3)

    assert "t_shared" in result["added_track_ids"]
    assert result["added_track_ids"].count("t_shared") == 1
    assert "t_shared" in result["skipped"]["duplicate_track_ids"]


def test_backfill_after_dedupe(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """When top 5 has duplicates, backfills from tracks 6-10 to reach target count."""
    # Artist1 has tracks t1-t5
    a1_tracks = [_track(f"t{i}", f"Song{i}") for i in range(1, 11)]
    _setup_artist(playlist_spotify, "a1", "Artist1", a1_tracks)

    # Artist2 has t1,t2 as duplicates then unique t6-t13
    a2_tracks = [
        _track("t1", "Song1"),  # dup
        _track("t2", "Song2"),  # dup
        _track("t6", "Song6"),
        _track("t7", "Song7"),
        _track("t8", "Song8"),
        _track("t9", "Song9"),
        _track("t10", "Song10"),
        _track("t11", "Song11"),
    ]
    _setup_artist(playlist_spotify, "a2", "Artist2", a2_tracks)

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1", "Artist2"], tracks_per_artist=5)

    # Artist1 should get 5 tracks
    a1_entry = result["per_artist"][0]
    assert len(a1_entry["added_track_ids"]) == 5

    # Artist2 should backfill to get 5 unique tracks (skipping t1, t2 as dupes)
    a2_entry = result["per_artist"][1]
    assert len(a2_entry["added_track_ids"]) == 5
    assert "t1" not in a2_entry["added_track_ids"]
    assert "t2" not in a2_entry["added_track_ids"]


def test_backfill_exhausted(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """Artist has only 3 unique tracks left after de-dupe → gets 3 (not 5), no crash."""
    a1_tracks = [_track(f"t{i}", f"Song{i}") for i in range(1, 6)]
    _setup_artist(playlist_spotify, "a1", "Artist1", a1_tracks)

    # Artist2 has t1-t4 as dupes and only t6, t7 unique
    a2_tracks = [
        _track("t1", "Dup1"),
        _track("t2", "Dup2"),
        _track("t3", "Dup3"),
        _track("t4", "Dup4"),
        _track("t6", "Unique6"),
        _track("t7", "Unique7"),
    ]
    _setup_artist(playlist_spotify, "a2", "Artist2", a2_tracks)

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1", "Artist2"], tracks_per_artist=5)

    a2_entry = result["per_artist"][1]
    assert len(a2_entry["added_track_ids"]) == 2
    assert set(a2_entry["added_track_ids"]) == {"t6", "t7"}


def test_tracks_per_artist_truncation(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """10 tracks from API → only first N used (no de-dupe scenario)."""
    tracks = [_track(f"t{i}", f"Song{i}") for i in range(1, 11)]
    _setup_artist(playlist_spotify, "a1", "Artist1", tracks)

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1"], tracks_per_artist=3)

    a1_entry = result["per_artist"][0]
    assert len(a1_entry["added_track_ids"]) == 3
    assert a1_entry["added_track_ids"] == ["t1", "t2", "t3"]
    assert a1_entry["top_track_ids"] == ["t1", "t2", "t3"]


def test_empty_top_tracks(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """Artist with 0 tracks → empty lists, no crash."""
    _setup_artist(playlist_spotify, "a1", "Artist1", [])

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1"])

    a1_entry = result["per_artist"][0]
    assert a1_entry["added_track_ids"] == []
    assert a1_entry["top_track_ids"] == []
    assert result["added_track_ids"] == []


def test_unavailable_tracks_filtered(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """Track without market in available_markets → goes to unavailable_in_market."""
    _setup_artist(playlist_spotify, "a1", "Artist1", [
        _track("t1", "Available", markets=["US", "GB"]),
        _track("t2", "NotAvailable", markets=["GB"]),
        _track("t3", "AlsoAvailable", markets=["US"]),
    ])

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1"])

    assert "t1" in result["added_track_ids"]
    assert "t3" in result["added_track_ids"]
    assert "t2" not in result["added_track_ids"]
    assert "t2" in result["skipped"]["unavailable_in_market"]


def test_dry_run_output_shape(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """Dry run: playlist is null, tracks still populated."""
    _setup_artist(playlist_spotify, "a1", "Artist1", [
        _track("t1", "Song1"), _track("t2", "Song2"),
    ])

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1"], dry_run=True)

    assert result["playlist"] is None
    assert len(result["added_track_ids"]) == 2
    assert len(result["per_artist"]) == 1
    assert playlist_spotify._created_playlists == []


def test_output_schema_keys(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """All required keys present in output dict."""
    _setup_artist(playlist_spotify, "a1", "Artist1", [_track("t1", "Song1")])

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1"])

    expected_keys = {"generated_at", "market", "playlist", "added_track_ids", "skipped", "per_artist", "unresolved"}
    assert set(result.keys()) == expected_keys
    assert set(result["skipped"].keys()) == {"duplicate_track_ids", "unavailable_in_market"}

    per_artist_keys = {"artist_id", "name", "top_track_ids", "added_track_ids"}
    for entry in result["per_artist"]:
        assert set(entry.keys()) == per_artist_keys


def test_auto_generated_description(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """When description is None, auto-generates with artist count."""
    _setup_artist(playlist_spotify, "a1", "Artist1", [_track("t1", "Song1")])
    _setup_artist(playlist_spotify, "a2", "Artist2", [_track("t2", "Song2")])

    artists_file = _write_artists_file(tmp_path, ["Artist1", "Artist2"])

    with patch.object(playlist_spotify, "send", wraps=playlist_spotify.send):
        result = run_playlist(
            spotify=playlist_spotify,
            artists_file=artists_file,
            artist_cache_path=cache_path,
            top_tracks_cache_path=top_tracks_cache_path,
            market="US",
            playlist_name="Test Mix",
            playlist_description=None,
            tracks_per_artist=5,
            dry_run=False,
            non_interactive=True,
            skip_unresolved=True,
        )

    # The auto-generated description should mention artist count
    assert len(playlist_spotify._created_playlists) == 1
    created_body = playlist_spotify._created_playlists[0]
    assert "2 artists" in created_body.get("description", "")


def test_top_tracks_cache_hit(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """Cached tracks are used without API call; cache key includes market."""
    _setup_artist(playlist_spotify, "a1", "Artist1", [])  # Empty API tracks

    # Pre-populate cache with tracks
    cache_data = {
        "a1:US": {
            "artist_name": "Artist1",
            "fetched_at": "2026-01-01T00:00:00+00:00",
            "tracks": [_track("t_cached", "Cached Song")],
        }
    }
    top_tracks_cache_path.parent.mkdir(parents=True, exist_ok=True)
    top_tracks_cache_path.write_text(json.dumps(cache_data), encoding="utf-8")

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1"])

    # Should use cached track, not make an API call
    assert playlist_spotify.top_tracks_calls == 0
    assert "t_cached" in result["added_track_ids"]


def test_refresh_tracks_bypasses_cache(
    playlist_spotify: FakePlaylistSpotify, tmp_path: Path, cache_path: Path, top_tracks_cache_path: Path
) -> None:
    """With refresh_tracks=True, cache is ignored and API is called."""
    _setup_artist(playlist_spotify, "a1", "Artist1", [_track("t_fresh", "Fresh Song")])

    # Pre-populate cache with different tracks
    cache_data = {
        "a1:US": {
            "artist_name": "Artist1",
            "fetched_at": "2026-01-01T00:00:00+00:00",
            "tracks": [_track("t_stale", "Stale Song")],
        }
    }
    top_tracks_cache_path.parent.mkdir(parents=True, exist_ok=True)
    top_tracks_cache_path.write_text(json.dumps(cache_data), encoding="utf-8")

    result = _run(playlist_spotify, tmp_path, cache_path, top_tracks_cache_path,
                  artist_names=["Artist1"], refresh_tracks=True)

    assert playlist_spotify.top_tracks_calls == 1
    assert "t_fresh" in result["added_track_ids"]
    assert "t_stale" not in result["added_track_ids"]
