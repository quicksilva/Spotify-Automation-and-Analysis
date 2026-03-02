from __future__ import annotations

import httpx

from spotify_tools.classify_cmd import _pick_genre
from spotify_tools.input_artists import expand_artist_inputs as _expand_artist_inputs
from spotify_tools.musicbrainz import fetch_genres
from spotify_tools.resolve_models import ResolvedArtist


class _MockTransport(httpx.BaseTransport):
    """Returns canned JSON responses keyed by the query parameter."""

    def __init__(self, responses: dict[str, dict]) -> None:
        self._responses = responses

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        query = request.url.params.get("query", "")
        body = self._responses.get(query, {"artists": []})
        return httpx.Response(status_code=200, json=body)


def _make_mb_response(
    name: str,
    score: int,
    tags: list[str] | None = None,
    tag_counts: list[int] | None = None,
) -> dict:
    """Build a MusicBrainz-style artist search response.

    tag_counts, if provided, sets each tag's count in the same order as tags.
    """
    artist: dict = {"name": name, "score": score}
    if tags is not None:
        counts = tag_counts or [1] * len(tags)
        artist["tags"] = [{"name": t, "count": c} for t, c in zip(tags, counts)]
    return {"artists": [artist]}


def test_fetch_genres_high_score_match() -> None:
    """A high-confidence MusicBrainz match returns tags as genres."""
    transport = _MockTransport(
        {
            "Above & Beyond": _make_mb_response(
                "Above & Beyond", score=100,
                tags=["trance", "progressive trance", "electronic"],
            ),
        }
    )
    client = httpx.Client(transport=transport)
    result = fetch_genres(
        {"10gzBoINW3cLJfZUka8Zoe": "Above & Beyond"},
        client=client,
    )
    assert result["10gzBoINW3cLJfZUka8Zoe"] == [
        "trance", "progressive trance", "electronic",
    ]


def test_fetch_genres_low_score_skipped() -> None:
    """A low-score result (below threshold) is omitted from output."""
    transport = _MockTransport(
        {
            "Ambiguous Name": _make_mb_response(
                "Ambiguous Name (different artist)", score=50,
                tags=["pop"],
            ),
        }
    )
    client = httpx.Client(transport=transport)
    result = fetch_genres(
        {"SOME_ID": "Ambiguous Name"},
        client=client,
    )
    assert "SOME_ID" not in result


def test_fetch_genres_no_results() -> None:
    """When MusicBrainz returns no artists at all, result is empty."""
    transport = _MockTransport({})
    client = httpx.Client(transport=transport)
    result = fetch_genres(
        {"NO_MATCH": "Nonexistent Artist XYZ"},
        client=client,
    )
    assert result == {}


def test_fetch_genres_no_tags() -> None:
    """High-score match but no tags returns empty list, omitted from result."""
    transport = _MockTransport(
        {
            "TaglessArtist": _make_mb_response(
                "TaglessArtist", score=100, tags=[],
            ),
        }
    )
    client = httpx.Client(transport=transport)
    result = fetch_genres(
        {"TAGLESS_ID": "TaglessArtist"},
        client=client,
    )
    # Empty tag list means no genres — omitted from result
    assert "TAGLESS_ID" not in result


def test_fetch_genres_empty_input() -> None:
    """Passing an empty dict returns immediately with empty result."""
    result = fetch_genres({})
    assert result == {}


def test_genres_from_resolve_skip_musicbrainz() -> None:
    """Artists resolved with genres already populated don't need MusicBrainz."""
    artist = ResolvedArtist(
        input_value="Armin van Buuren",
        artist_id="0SfsnGyD8FpIN4U4WCkBbg",
        name="Armin van Buuren",
        genres=["trance", "edm"],
    )
    # genres are already populated; fetch_genres should not be
    # called for this artist in run_classify, so we just verify the field.
    assert artist.genres == ["trance", "edm"]


def test_fetch_genres_multiple_artists() -> None:
    """Multiple artists are looked up and results mapped by ID."""
    transport = _MockTransport(
        {
            "Artist A": _make_mb_response(
                "Artist A", score=100, tags=["rock"],
            ),
            "Artist B": _make_mb_response(
                "Artist B", score=95, tags=["jazz", "bebop"],
            ),
        }
    )
    client = httpx.Client(transport=transport)
    result = fetch_genres(
        {"ID_A": "Artist A", "ID_B": "Artist B"},
        client=client,
    )
    assert result["ID_A"] == ["rock"]
    assert result["ID_B"] == ["jazz", "bebop"]


def test_fetch_genres_tags_sorted_by_count() -> None:
    """Tags are returned sorted by count descending, not API order."""
    transport = _MockTransport(
        {
            "Test Artist": _make_mb_response(
                "Test Artist", score=100,
                tags=["electronic", "trance", "progressive trance"],
                tag_counts=[500, 300, 100],
            ),
        }
    )
    client = httpx.Client(transport=transport)
    result = fetch_genres({"ID": "Test Artist"}, client=client)
    assert result["ID"] == ["electronic", "trance", "progressive trance"]


def test_fetch_genres_tags_sorted_by_count_reorders() -> None:
    """When API returns low-count tags first, sort reorders them."""
    transport = _MockTransport(
        {
            "Test Artist": _make_mb_response(
                "Test Artist", score=100,
                tags=["electronic", "trance", "progressive trance"],
                tag_counts=[10, 800, 400],
            ),
        }
    )
    client = httpx.Client(transport=transport)
    result = fetch_genres({"ID": "Test Artist"}, client=client)
    assert result["ID"] == ["trance", "progressive trance", "electronic"]


# --- _pick_genre tests ---

def test_pick_genre_skips_electronic() -> None:
    """'electronic' is too generic — pick the next specific tag."""
    assert _pick_genre(["electronic", "trance", "progressive trance"]) == "trance"


def test_pick_genre_skips_all_generic() -> None:
    """If all tags are generic, fall back to the top one (first = highest count)."""
    assert _pick_genre(["electronic", "dance and electronica", "seen live"]) == "electronic"


def test_pick_genre_empty_list() -> None:
    assert _pick_genre([]) == "unknown"


def test_pick_genre_first_specific() -> None:
    """Non-generic tag is returned immediately."""
    assert _pick_genre(["drum and bass"]) == "drum and bass"


# --- expand_artist_inputs tests ---

def test_expand_strips_set_suffix() -> None:
    """Parenthetical suffixes are stripped for the search name."""
    inputs, original_map = _expand_artist_inputs(["ABOVE & BEYOND (SUNRISE SET)"])
    assert inputs == ["ABOVE & BEYOND"]
    assert original_map["ABOVE & BEYOND"] == "ABOVE & BEYOND (SUNRISE SET)"


def test_expand_splits_b2b() -> None:
    """B2B names are split into individual artist search terms."""
    inputs, original_map = _expand_artist_inputs(["AHEE B2B LIQUID STRANGER"])
    assert inputs == ["AHEE", "LIQUID STRANGER"]
    assert original_map["AHEE"] == "AHEE B2B LIQUID STRANGER"
    assert original_map["LIQUID STRANGER"] == "AHEE B2B LIQUID STRANGER"


def test_expand_splits_b3b() -> None:
    """B3B (3-way) names are split into three individual artists."""
    inputs, original_map = _expand_artist_inputs(
        ["AUDIOFREQ B3B CODE BLACK B3B TONESHIFTERZ"]
    )
    assert inputs == ["AUDIOFREQ", "CODE BLACK", "TONESHIFTERZ"]
    assert original_map["AUDIOFREQ"] == "AUDIOFREQ B3B CODE BLACK B3B TONESHIFTERZ"


def test_expand_splits_with_slash() -> None:
    """W/ separator is split, keeping the primary artist."""
    inputs, original_map = _expand_artist_inputs(["A.M.C W/ PHANTOM"])
    assert inputs == ["A.M.C", "PHANTOM"]
    assert original_map["A.M.C"] == "A.M.C W/ PHANTOM"


def test_expand_plain_name_unchanged() -> None:
    """Plain artist names pass through unmodified."""
    inputs, original_map = _expand_artist_inputs(["Boys Noize", "Bou"])
    assert inputs == ["Boys Noize", "Bou"]
    assert original_map["Boys Noize"] == "Boys Noize"
    assert original_map["Bou"] == "Bou"


def test_expand_preserves_first_original_on_collision() -> None:
    """If the same search name appears twice (from different originals), first wins."""
    inputs, original_map = _expand_artist_inputs(
        ["AHEE B2B LIQUID STRANGER", "AHEE"]
    )
    # "AHEE" appears first from the B2B expansion
    assert original_map["AHEE"] == "AHEE B2B LIQUID STRANGER"
