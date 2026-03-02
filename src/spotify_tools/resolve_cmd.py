from __future__ import annotations

import csv
import logging
from pathlib import Path

import tekore as tk

from spotify_tools.input_artists import expand_artist_inputs, load_artist_inputs
from spotify_tools.resolve_artists import BatchResolutionResult, ResolvedMappingRow, ReviewRow, resolve_artists_batch


def run_resolve(
    spotify: tk.Spotify,
    artists_file: str,
    resolved_out: str,
    review_out: str,
    cache_path: Path,
    review_in: str | None,
    max_candidates: int,
    search_rps: float,
    auto_popularity_gap: int,
    auto_follower_ratio: float,
) -> BatchResolutionResult:
    raw_inputs = load_artist_inputs(artists_file)
    if not raw_inputs:
        raise ValueError("No artists found in the provided artists file.")

    artist_inputs, original_map = expand_artist_inputs(raw_inputs)

    result = resolve_artists_batch(
        spotify=spotify,
        artist_inputs=artist_inputs,
        cache_path=cache_path,
        review_in_path=Path(review_in) if review_in else None,
        max_candidates=max_candidates,
        search_rps=search_rps,
        auto_popularity_gap=auto_popularity_gap,
        auto_follower_ratio=auto_follower_ratio,
    )

    _write_resolved_csv(Path(resolved_out), result.resolved, original_map)
    _write_review_csv(Path(review_out), result.review)

    logging.info(
        "Resolve complete: %s resolved, %s review rows.",
        len(result.resolved),
        len(result.review),
    )
    return result


def _write_resolved_csv(
    path: Path,
    rows: list[ResolvedMappingRow],
    original_map: dict[str, str] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "input",
        "input_norm",
        "artist_id",
        "artist_name",
        "source",
        "reason",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            original = (original_map or {}).get(row.input_value, row.input_value)
            writer.writerow(
                {
                    "input": original,
                    "input_norm": row.input_norm,
                    "artist_id": row.artist_id,
                    "artist_name": row.artist_name,
                    "source": row.source,
                    "reason": row.reason,
                }
            )


def _write_review_csv(path: Path, rows: list[ReviewRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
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
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            top_genres = ""
            if row.top_genres:
                top_genres = ";".join(row.top_genres[:3])
            writer.writerow(
                {
                    "query": row.query,
                    "query_norm": row.query_norm,
                    "status": row.status,
                    "candidate_rank": _blank_if_none(row.candidate_rank),
                    "candidate_id": _blank_if_none(row.candidate_id),
                    "candidate_name": _blank_if_none(row.candidate_name),
                    "followers_total": _blank_if_none(row.followers_total),
                    "popularity": _blank_if_none(row.popularity),
                    "top_genres": top_genres,
                    "chosen": "",
                }
            )


def _blank_if_none(value: object | None) -> str:
    if value is None:
        return ""
    return str(value)
