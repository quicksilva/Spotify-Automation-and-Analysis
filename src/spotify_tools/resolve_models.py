from __future__ import annotations

import sys
from dataclasses import dataclass


def _dataclass_compat(*args: object, **kwargs: object):
    if sys.version_info < (3, 10):
        kwargs.pop("slots", None)
    return dataclass(*args, **kwargs)


@_dataclass_compat(slots=True)
class ArtistCandidate:
    id: str
    name: str
    followers_total: int | None = None
    genres: list[str] | None = None
    popularity: int | None = None


@_dataclass_compat(slots=True)
class ResolvedArtist:
    input_value: str
    artist_id: str
    name: str
    genres: list[str] | None = None


@_dataclass_compat(slots=True)
class ResolutionResult:
    resolved: list[ResolvedArtist]
    unresolved: list[str]


@_dataclass_compat(slots=True)
class ResolvedMappingRow:
    input_value: str
    input_norm: str
    artist_id: str
    artist_name: str
    source: str
    reason: str


@_dataclass_compat(slots=True)
class ReviewRow:
    query: str
    query_norm: str
    status: str
    candidate_rank: int | None
    candidate_id: str | None
    candidate_name: str | None
    followers_total: int | None
    popularity: int | None
    top_genres: list[str] | None


@_dataclass_compat(slots=True)
class BatchResolutionResult:
    resolved: list[ResolvedMappingRow]
    review: list[ReviewRow]
