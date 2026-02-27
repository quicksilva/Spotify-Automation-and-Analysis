from __future__ import annotations

from pathlib import Path

from spotify_tools.resolve_batch import resolve_artists_batch
from spotify_tools.resolve_cache import load_cache


def _artist_payload(
    artist_id: str,
    name: str,
    popularity: int | None = None,
    followers: int | None = None,
    genres: list[str] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {"id": artist_id, "name": name}
    if popularity is not None:
        payload["popularity"] = popularity
    if followers is not None:
        payload["followers"] = {"total": followers}
    if genres is not None:
        payload["genres"] = genres
    return payload


def test_explicit_identifier_resolves_and_sets_source_and_reason(
    fake_spotify, tmp_cache_path: Path
) -> None:
    artist_id = "1vCWHaC5f2uS3yhpwWbIA6"
    fake_spotify.artists_by_id[artist_id] = _artist_payload(artist_id, "Avicii")

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=[artist_id],
        cache_path=tmp_cache_path,
        review_in_path=None,
    )

    assert len(result.resolved) == 1
    row = result.resolved[0]
    assert row.artist_id == artist_id
    assert row.source == "id"
    assert row.reason == "explicit_identifier"
    assert result.review == []


def test_review_in_overrides_cache(fake_spotify, tmp_path: Path, write_review_csv) -> None:
    cache_path = tmp_path / "artist_cache.json"
    cache_path.write_text('{"radiohead": "id1"}', encoding="utf-8")
    review_path = tmp_path / "review.csv"
    write_review_csv(
        review_path,
        [{"query_norm": "radiohead", "query": "Radiohead", "candidate_id": "id2", "chosen": "1"}],
    )

    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead")
    fake_spotify.artists_by_id["id2"] = _artist_payload("id2", "Radiohead")

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead"],
        cache_path=cache_path,
        review_in_path=review_path,
    )

    assert result.resolved[0].artist_id == "id2"
    assert result.resolved[0].source == "review_in"
    assert result.resolved[0].reason == "review_in"
    assert load_cache(cache_path) == {"radiohead": "id2"}


def test_cache_hit_resolves_without_search(fake_spotify, tmp_path: Path) -> None:
    cache_path = tmp_path / "artist_cache.json"
    cache_path.write_text('{"radiohead": "id1"}', encoding="utf-8")
    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead")

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead"],
        cache_path=cache_path,
        review_in_path=None,
    )

    assert result.resolved[0].artist_id == "id1"
    assert result.resolved[0].source == "cache"
    assert fake_spotify.search_calls == 0


def test_search_zero_candidates_emits_unresolved_review_row(
    fake_spotify, tmp_cache_path: Path
) -> None:
    fake_spotify.search_results["Radiohead"] = []

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead"],
        cache_path=tmp_cache_path,
        review_in_path=None,
    )

    assert len(result.review) == 1
    assert result.review[0].status == "unresolved"


def test_search_single_candidate_auto_resolves(fake_spotify, tmp_cache_path: Path) -> None:
    fake_spotify.search_results["Radiohead"] = [{"id": "id1", "name": "Radiohead"}]
    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead")

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead"],
        cache_path=tmp_cache_path,
        review_in_path=None,
    )

    row = result.resolved[0]
    assert row.artist_id == "id1"
    assert row.source == "auto"
    assert row.reason == "single_candidate"


def test_ambiguous_exact_match_auto_picks_exact_match(
    fake_spotify, tmp_cache_path: Path
) -> None:
    fake_spotify.search_results["Radiohead"] = [
        {"id": "id1", "name": "Radiohead"},
        {"id": "id2", "name": "Radiohead Tribute"},
    ]
    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead", popularity=50)
    fake_spotify.artists_by_id["id2"] = _artist_payload("id2", "Radiohead Tribute", popularity=10)

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead"],
        cache_path=tmp_cache_path,
        review_in_path=None,
    )

    row = result.resolved[0]
    assert row.artist_id == "id1"
    assert row.reason == "exact_match"


def test_ambiguous_exact_match_multiple_picks_best(
    fake_spotify, tmp_cache_path: Path
) -> None:
    fake_spotify.search_results["Radiohead"] = [
        {"id": "id1", "name": "Radiohead"},
        {"id": "id2", "name": "Radiohead"},
    ]
    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead", popularity=40)
    fake_spotify.artists_by_id["id2"] = _artist_payload("id2", "Radiohead", popularity=70)

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead"],
        cache_path=tmp_cache_path,
        review_in_path=None,
    )

    row = result.resolved[0]
    assert row.artist_id == "id2"
    assert row.reason == "exact_match_best"


def test_ambiguous_popularity_gap_picks_top(
    fake_spotify, tmp_cache_path: Path
) -> None:
    fake_spotify.search_results["Radiohead"] = [
        {"id": "id1", "name": "Radiohead A"},
        {"id": "id2", "name": "Radiohead B"},
    ]
    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead A", popularity=90)
    fake_spotify.artists_by_id["id2"] = _artist_payload("id2", "Radiohead B", popularity=60)

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead"],
        cache_path=tmp_cache_path,
        review_in_path=None,
        auto_popularity_gap=15,
    )

    row = result.resolved[0]
    assert row.artist_id == "id1"
    assert row.reason == "popularity_gap"


def test_ambiguous_followers_ratio_picks_top(
    fake_spotify, tmp_cache_path: Path
) -> None:
    fake_spotify.search_results["Radiohead"] = [
        {"id": "id1", "name": "Radiohead A"},
        {"id": "id2", "name": "Radiohead B"},
    ]
    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead A", followers=1000)
    fake_spotify.artists_by_id["id2"] = _artist_payload("id2", "Radiohead B", followers=50)

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead"],
        cache_path=tmp_cache_path,
        review_in_path=None,
        auto_follower_ratio=10.0,
    )

    row = result.resolved[0]
    assert row.artist_id == "id1"
    assert row.reason == "followers_ratio"


def test_ambiguous_no_auto_pick_writes_review_rows_for_each_candidate(
    fake_spotify, tmp_cache_path: Path
) -> None:
    fake_spotify.search_results["Radiohead"] = [
        {"id": "id1", "name": "Radiohead A"},
        {"id": "id2", "name": "Radiohead B"},
    ]
    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead A", popularity=50)
    fake_spotify.artists_by_id["id2"] = _artist_payload("id2", "Radiohead B", popularity=48)

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead"],
        cache_path=tmp_cache_path,
        review_in_path=None,
    )

    assert result.resolved == []
    assert len(result.review) == 2
    assert {row.status for row in result.review} == {"ambiguous"}


def test_duplicate_inputs_share_one_query_and_resolve_all_indices(
    fake_spotify, tmp_cache_path: Path
) -> None:
    fake_spotify.search_results["Radiohead"] = [{"id": "id1", "name": "Radiohead"}]
    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead")

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=["Radiohead", "Radiohead"],
        cache_path=tmp_cache_path,
        review_in_path=None,
    )

    assert len(result.resolved) == 2
    assert all(row.artist_id == "id1" for row in result.resolved)
    assert fake_spotify.search_calls == 1


def test_cache_is_updated_only_for_auto_and_review_in_sources(
    fake_spotify, tmp_path: Path
) -> None:
    cache_path = tmp_path / "artist_cache.json"
    artist_id = "1vCWHaC5f2uS3yhpwWbIA6"
    fake_spotify.artists_by_id[artist_id] = _artist_payload(artist_id, "Avicii")
    fake_spotify.search_results["Radiohead"] = [{"id": "id1", "name": "Radiohead"}]
    fake_spotify.artists_by_id["id1"] = _artist_payload("id1", "Radiohead")

    result = resolve_artists_batch(
        spotify=fake_spotify,
        artist_inputs=[artist_id, "Radiohead"],
        cache_path=cache_path,
        review_in_path=None,
    )

    assert {row.source for row in result.resolved} == {"id", "auto"}
    cache = load_cache(cache_path)
    assert cache == {"radiohead": "id1"}
