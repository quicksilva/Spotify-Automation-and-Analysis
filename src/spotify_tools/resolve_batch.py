from __future__ import annotations

import csv
import logging
from pathlib import Path

import tekore as tk

from spotify_tools.input_artists import parse_artist_identifier_with_source
from spotify_tools.resolve_cache import load_cache, save_cache
from spotify_tools.resolve_models import (
    ArtistCandidate,
    BatchResolutionResult,
    ResolvedMappingRow,
    ReviewRow,
)
from spotify_tools.resolve_policy import auto_pick_candidate, normalize_input
from spotify_tools.resolve_spotify import (
    get_artist_candidate_by_id,
    hydrate_artist_candidates_bulk,
    search_artist_candidates,
)
from spotify_tools.spotify_api import RateLimiter, send_with_retry


def load_review_choices(review_path: Path) -> dict[str, str]:
    if not review_path.exists():
        raise ValueError(f"Review file not found: {review_path}")
    with review_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return {}
        chosen: dict[str, str] = {}
        duplicates: set[str] = set()
        for row in reader:
            query_norm = normalize_input(row.get("query_norm") or row.get("query") or "")
            if not query_norm:
                continue
            chosen_value = (row.get("chosen") or "").strip()
            if chosen_value != "1":
                continue
            candidate_id = (row.get("candidate_id") or "").strip()
            if not candidate_id:
                raise ValueError(
                    f"Review file missing candidate_id for chosen row (query_norm={query_norm})."
                )
            if query_norm in chosen:
                duplicates.add(query_norm)
            else:
                chosen[query_norm] = candidate_id
        if duplicates:
            duplicates_list = ", ".join(sorted(duplicates))
            raise ValueError(f"Review file has multiple chosen rows for: {duplicates_list}")
    return chosen


class BatchResolver:
    def __init__(
        self,
        spotify: tk.Spotify,
        artist_inputs: list[str],
        cache_path: Path,
        review_in_path: Path | None,
        max_candidates: int,
        search_rps: float,
        auto_popularity_gap: int,
        auto_follower_ratio: float,
    ) -> None:
        self.spotify = spotify
        self.artist_inputs = artist_inputs
        self.cache_path = cache_path
        self.review_in_path = review_in_path
        self.max_candidates = max_candidates
        self.search_rps = search_rps
        self.auto_popularity_gap = auto_popularity_gap
        self.auto_follower_ratio = auto_follower_ratio

        self.review_choices = load_review_choices(review_in_path) if review_in_path else {}
        self.cache = load_cache(cache_path)
        self.cache_updated = False

        self.input_norms: list[str] = []
        self.resolved_by_index: list[ResolvedMappingRow | None] = [None] * len(artist_inputs)
        self.pending_queries: dict[str, list[int]] = {}
        self.query_display: dict[str, str] = {}
        self.query_order: list[str] = []
        self.review_rows: list[ReviewRow] = []
        self.reviewed_norms: set[str] = set()
        self.ambiguous_candidates: dict[str, list[ArtistCandidate]] = {}

        self.artist_by_id: dict[str, ArtistCandidate | None] = {}
        self.limiter = RateLimiter(search_rps)

    def run(self) -> BatchResolutionResult:
        self._collect_inputs()
        self._apply_review_choices()
        self._apply_cache_hits()
        self._search_candidates()
        self._resolve_ambiguous()

        if self.cache_updated:
            save_cache(self.cache_path, self.cache)

        resolved_rows = [row for row in self.resolved_by_index if row is not None]
        return BatchResolutionResult(resolved=resolved_rows, review=self.review_rows)

    def _send(self, request: tk.Request) -> tk.Response:
        return send_with_retry(self.spotify, request)

    def _get_artist_by_id(self, artist_id: str) -> ArtistCandidate | None:
        if artist_id in self.artist_by_id:
            return self.artist_by_id[artist_id]
        artist = get_artist_candidate_by_id(self.spotify, artist_id, send=self._send)
        self.artist_by_id[artist_id] = artist
        return artist

    def _add_unresolved_review(self, query_norm: str, query: str) -> None:
        if query_norm in self.reviewed_norms:
            return
        self.review_rows.append(
            ReviewRow(
                query=query,
                query_norm=query_norm,
                status="unresolved",
                candidate_rank=None,
                candidate_id=None,
                candidate_name=None,
                followers_total=None,
                popularity=None,
                top_genres=None,
            )
        )
        self.reviewed_norms.add(query_norm)

    def _add_ambiguous_review(
        self, query_norm: str, query: str, candidates: list[ArtistCandidate]
    ) -> None:
        if query_norm in self.reviewed_norms:
            return
        for index, candidate in enumerate(candidates, start=1):
            self.review_rows.append(
                ReviewRow(
                    query=query,
                    query_norm=query_norm,
                    status="ambiguous",
                    candidate_rank=index,
                    candidate_id=candidate.id,
                    candidate_name=candidate.name,
                    followers_total=candidate.followers_total,
                    popularity=candidate.popularity,
                    top_genres=candidate.genres,
                )
            )
        self.reviewed_norms.add(query_norm)

    def _assign_resolution(
        self,
        query_norm: str,
        artist: ArtistCandidate,
        source: str,
        reason: str,
    ) -> None:
        indices = self.pending_queries.get(query_norm, [])
        for idx in indices:
            self.resolved_by_index[idx] = ResolvedMappingRow(
                input_value=self.artist_inputs[idx],
                input_norm=self.input_norms[idx],
                artist_id=artist.id,
                artist_name=artist.name,
                source=source,
                reason=reason,
            )
        if indices:
            self.pending_queries.pop(query_norm, None)
        if source in {"review_in", "auto"}:
            if self.cache.get(query_norm) != artist.id:
                self.cache[query_norm] = artist.id
                self.cache_updated = True

    def _collect_inputs(self) -> None:
        for idx, raw_input in enumerate(self.artist_inputs):
            input_norm = normalize_input(raw_input)
            self.input_norms.append(input_norm)
            parsed = parse_artist_identifier_with_source(raw_input)
            if parsed:
                artist_id, source = parsed
                artist = self._get_artist_by_id(artist_id)
                if artist:
                    self.resolved_by_index[idx] = ResolvedMappingRow(
                        input_value=raw_input,
                        input_norm=input_norm,
                        artist_id=artist.id,
                        artist_name=artist.name,
                        source=source,
                        reason="explicit_identifier",
                    )
                else:
                    self._add_unresolved_review(input_norm, raw_input)
                continue

            if input_norm not in self.pending_queries:
                self.pending_queries[input_norm] = []
                self.query_display[input_norm] = raw_input
                self.query_order.append(input_norm)
            self.pending_queries[input_norm].append(idx)

    def _apply_review_choices(self) -> None:
        for query_norm in list(self.pending_queries.keys()):
            chosen_id = self.review_choices.get(query_norm)
            if not chosen_id:
                continue
            artist = self._get_artist_by_id(chosen_id)
            if artist:
                self._assign_resolution(query_norm, artist, source="review_in", reason="review_in")
            else:
                logging.warning(
                    "Review choice for %r not found (artist_id=%s).",
                    query_norm,
                    chosen_id,
                )

    def _apply_cache_hits(self) -> None:
        for query_norm in list(self.pending_queries.keys()):
            cached_artist_id = self.cache.get(query_norm)
            if not cached_artist_id:
                continue
            artist = self._get_artist_by_id(cached_artist_id)
            if artist:
                self._assign_resolution(query_norm, artist, source="cache", reason="cache_hit")

    def _search_candidates(self) -> None:
        for query_norm in self.query_order:
            if query_norm not in self.pending_queries:
                continue
            query = self.query_display[query_norm]
            candidates = search_artist_candidates(
                self.spotify,
                query,
                limit=self.max_candidates,
                rate_limiter=self.limiter,
                send=self._send,
            )
            if not candidates:
                self._add_unresolved_review(query_norm, query)
                self.pending_queries.pop(query_norm, None)
                continue
            if len(candidates) == 1:
                self._assign_resolution(query_norm, candidates[0], source="auto", reason="single_candidate")
                continue
            self.ambiguous_candidates[query_norm] = candidates

    def _resolve_ambiguous(self) -> None:
        if self.ambiguous_candidates:
            hydrate_artist_candidates_bulk(self.spotify, self.ambiguous_candidates, self._send)

        for query_norm, candidates in self.ambiguous_candidates.items():
            if query_norm not in self.pending_queries:
                continue
            query = self.query_display[query_norm]
            if not candidates:
                self._add_unresolved_review(query_norm, query)
                self.pending_queries.pop(query_norm, None)
                continue

            picked = auto_pick_candidate(
                query_norm,
                candidates,
                self.auto_popularity_gap,
                self.auto_follower_ratio,
            )
            if picked:
                artist, reason = picked
                self._assign_resolution(query_norm, artist, source="auto", reason=reason)
                continue

            self._add_ambiguous_review(query_norm, query, candidates)
            self.pending_queries.pop(query_norm, None)


def resolve_artists_batch(
    spotify: tk.Spotify,
    artist_inputs: list[str],
    cache_path: Path,
    review_in_path: Path | None,
    max_candidates: int = 5,
    search_rps: float = 5.0,
    auto_popularity_gap: int = 15,
    auto_follower_ratio: float = 10.0,
) -> BatchResolutionResult:
    if max_candidates < 1:
        raise ValueError("--max-candidates must be at least 1.")
    if search_rps < 0:
        raise ValueError("--search-rps cannot be negative.")
    if auto_popularity_gap < 0:
        raise ValueError("--auto-popularity-gap cannot be negative.")
    if auto_follower_ratio < 0:
        raise ValueError("--auto-follower-ratio cannot be negative.")

    resolver = BatchResolver(
        spotify=spotify,
        artist_inputs=artist_inputs,
        cache_path=cache_path,
        review_in_path=review_in_path,
        max_candidates=max_candidates,
        search_rps=search_rps,
        auto_popularity_gap=auto_popularity_gap,
        auto_follower_ratio=auto_follower_ratio,
    )
    return resolver.run()
