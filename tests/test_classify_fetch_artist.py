from __future__ import annotations

from spotify_tools.classify_cmd import _fetch_artist_name_and_genres


class _FakeArtist:
    def __init__(self, name: str, genres: list[str]) -> None:
        self.name = name
        self.genres = genres


class _FakeSpotify:
    def __init__(self, artist) -> None:
        self._artist = artist

    def artist(self, artist_id: str):  # type: ignore[no-untyped-def]
        return self._artist


def test_fetch_artist_name_and_genres_uses_artist_method() -> None:
    spotify = _FakeSpotify(_FakeArtist("Above & Beyond", ["progressive trance", "uplifting trance"]))

    name, genres = _fetch_artist_name_and_genres(spotify, "10gzBoINW3cLJfZUka8Zoe")

    assert name == "Above & Beyond"
    assert genres == ["progressive trance", "uplifting trance"]

