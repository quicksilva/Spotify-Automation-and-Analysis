from __future__ import annotations

import csv
from pathlib import Path

from spotify_tools.resolve_cmd import _write_resolved_csv, _write_review_csv
from spotify_tools.resolve_models import ResolvedMappingRow, ReviewRow


def test_write_resolved_csv_has_expected_headers_and_rows(tmp_path: Path) -> None:
    path = tmp_path / "resolved.csv"
    rows = [
        ResolvedMappingRow(
            input_value="Radiohead",
            input_norm="radiohead",
            artist_id="id1",
            artist_name="Radiohead",
            source="auto",
            reason="single_candidate",
        )
    ]

    _write_resolved_csv(path, rows)

    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == [
            "input",
            "input_norm",
            "artist_id",
            "artist_name",
            "source",
            "reason",
        ]
        data = list(reader)
    assert data == [
        {
            "input": "Radiohead",
            "input_norm": "radiohead",
            "artist_id": "id1",
            "artist_name": "Radiohead",
            "source": "auto",
            "reason": "single_candidate",
        }
    ]


def test_write_review_csv_has_expected_headers_and_serializes_top_genres(tmp_path: Path) -> None:
    path = tmp_path / "review.csv"
    rows = [
        ReviewRow(
            query="Radiohead",
            query_norm="radiohead",
            status="ambiguous",
            candidate_rank=1,
            candidate_id="id1",
            candidate_name="Radiohead",
            followers_total=100,
            popularity=50,
            top_genres=["alt", "rock", "art", "extra"],
        )
    ]

    _write_review_csv(path, rows)

    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == [
            "query",
            "query_norm",
            "status",
            "candidate_rank",
            "candidate_id",
            "candidate_name",
            "followers_total",
            "popularity",
            "top_genres",
            "chosen",
        ]
        data = list(reader)
    assert data[0]["top_genres"] == "alt;rock;art"
