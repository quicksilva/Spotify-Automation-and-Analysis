from __future__ import annotations

from pathlib import Path

import pytest

from spotify_tools.resolve_batch import load_review_choices


def test_review_in_parses_chosen_rows_by_query_norm(tmp_path: Path, write_review_csv) -> None:
    review_path = tmp_path / "review.csv"
    write_review_csv(
        review_path,
        [
            {"query_norm": "radiohead", "query": "Radiohead", "candidate_id": "id1", "chosen": "1"},
            {"query_norm": "phoenix", "query": "Phoenix", "candidate_id": "id2", "chosen": "1"},
        ],
    )

    choices = load_review_choices(review_path)

    assert choices == {"radiohead": "id1", "phoenix": "id2"}


def test_review_in_uses_query_when_query_norm_missing(tmp_path: Path, write_review_csv) -> None:
    review_path = tmp_path / "review.csv"
    write_review_csv(
        review_path,
        [{"query_norm": "", "query": "Radiohead", "candidate_id": "id1", "chosen": "1"}],
    )

    choices = load_review_choices(review_path)

    assert choices == {"radiohead": "id1"}


def test_review_in_ignores_rows_without_chosen_1(tmp_path: Path, write_review_csv) -> None:
    review_path = tmp_path / "review.csv"
    write_review_csv(
        review_path,
        [
            {"query_norm": "radiohead", "query": "Radiohead", "candidate_id": "id1", "chosen": ""},
            {"query_norm": "phoenix", "query": "Phoenix", "candidate_id": "id2", "chosen": "0"},
        ],
    )

    choices = load_review_choices(review_path)

    assert choices == {}


def test_review_in_raises_when_chosen_missing_candidate_id(tmp_path: Path, write_review_csv) -> None:
    review_path = tmp_path / "review.csv"
    write_review_csv(
        review_path,
        [{"query_norm": "radiohead", "query": "Radiohead", "candidate_id": "", "chosen": "1"}],
    )

    with pytest.raises(ValueError, match="missing candidate_id"):
        load_review_choices(review_path)


def test_review_in_raises_on_multiple_chosen_for_same_query_norm(tmp_path: Path, write_review_csv) -> None:
    review_path = tmp_path / "review.csv"
    write_review_csv(
        review_path,
        [
            {"query_norm": "radiohead", "query": "Radiohead", "candidate_id": "id1", "chosen": "1"},
            {"query_norm": "radiohead", "query": "Radiohead", "candidate_id": "id2", "chosen": "1"},
        ],
    )

    with pytest.raises(ValueError, match="multiple chosen rows"):
        load_review_choices(review_path)
