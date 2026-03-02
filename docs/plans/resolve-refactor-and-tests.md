# Resolve Refactor + Tests Plan

## Scope
Document a concrete refactor plan for `resolve_artists_batch` and a pytest unit-test skeleton for the `spotify-tools resolve` workflow. This plan is intended to be executed later; it should not change user-facing CLI flags or CSV output schema.

## Status
Done (2026-02-23). Refactor and unit tests implemented without changing CLI flags or CSV schemas.

## Goals
- Keep `spotify-tools resolve` behavior and CSV columns unchanged.
- Make the batch resolver modular and unit-testable (no nested closures, minimal shared mutable state).
- Deduplicate candidate-selection heuristics so interactive and batch resolution stay aligned.
- Add unit tests for resolve behavior and CSV serialization (no network calls).

## Non-goals
- No real Spotify integration tests.
- No CLI UX changes.
- No changes to OAuth/token caching.

## Refactor Overview (Module Boundaries)

### New modules
- `src/spotify_tools/resolve_models.py`
  - Owns dataclasses: `ArtistCandidate`, `ResolvedArtist`, `ResolutionResult`, `ResolvedMappingRow`, `ReviewRow`, `BatchResolutionResult`.
  - No Spotify IO, no CSV IO.

- `src/spotify_tools/resolve_policy.py`
  - Owns pure logic: input normalization + shared heuristic selection.
  - Exposes:
    - `normalize_input(value: str) -> str`
    - `pick_best_candidate(candidates: list[ArtistCandidate]) -> ArtistCandidate`
    - `auto_pick_candidate(query_norm: str, candidates: list[ArtistCandidate], popularity_gap: int, follower_ratio: float) -> tuple[ArtistCandidate, str] | None`
  - Reasons emitted by `auto_pick_candidate`: `exact_match`, `exact_match_best`, `popularity_gap`, `followers_ratio`.

- `src/spotify_tools/resolve_spotify.py`
  - Owns Spotify request plumbing, retry/throttle, hydration helpers.
  - Exposes:
    - `RateLimiter(rps: float | None)`
    - `send_with_retry(spotify, request, max_retries=3) -> response`
    - `get_artist_candidate_by_id(...) -> ArtistCandidate | None`
    - `search_artist_candidates(...) -> list[ArtistCandidate]`
    - `hydrate_artist_candidates(...) -> None`
    - `hydrate_artist_candidates_bulk(...) -> None`

- `src/spotify_tools/resolve_batch.py`
  - Owns batch orchestration for `resolve_artists_batch`.
  - Contains:
    - `load_review_choices(review_path: Path) -> dict[str, str]`
    - `BatchResolver` class that stores state and provides small single-purpose methods.
  - No CLI or CSV writing.

### Existing modules updated (no interface changes)
- `src/spotify_tools/resolve_artists.py`
  - Keeps interactive resolver (`resolve_artists`) and prompting.
  - Re-exports `resolve_artists_batch` from `resolve_batch` so imports remain stable.
  - Updates interactive selection to call shared policy (`auto_pick_candidate`) after hydration.
- `src/spotify_tools/resolve_cmd.py`
  - No behavior change; continues to write `resolved_out` and `review_out` CSVs.

## Step-by-step Refactor Sequence
1. Create `resolve_models.py`; move dataclasses and update imports.
2. Create `resolve_policy.py`; extract normalization + heuristic selection; update interactive `_choose_candidate` to use it.
3. Create `resolve_spotify.py`; move retry/throttle/search/hydration helpers; update callers.
4. Create `resolve_batch.py`; move batch logic and replace nested closures with a `BatchResolver` class and small methods.
5. Replace the old `resolve_artists_batch` body with a thin wrapper calling `resolve_batch.resolve_artists_batch`.
6. Verify resolve CSV columns and reasons remain unchanged.

## Behavior Invariants To Preserve
- `source` values: `id`, `uri`, `url`, `cache`, `review_in`, `auto`.
- `reason` values already emitted remain unchanged, including:
  - `explicit_identifier`, `review_in`, `cache_hit`, `single_candidate`,
  - `exact_match`, `exact_match_best`, `popularity_gap`, `followers_ratio`.
- Cache write policy remains: update cache only for `source in {"review_in", "auto"}`.
- Review CSV remains “one row per candidate” for ambiguous queries plus one row for unresolved queries.

## Test Plan (pytest; unit-only)

### Pytest dependency approach (optional dev deps)
- Update `pyproject.toml` with:
  - `[project.optional-dependencies]`
  - `dev = ["pytest>=8,<9"]`
- Commands:
  - `pip install -e .[dev]`
  - `pytest`

### Test layout
- `tests/conftest.py`
  - `fake_spotify` fixture: object with `.send(request)` returning deterministic `FakeResponse(status_code, content, headers)`.
  - Routes by `request.url`:
    - `search` returns `{"artists": {"items": [...]}}`
    - `artists` bulk returns `{"artists": [...]}` for hydration
    - `artists/{id}` returns `{"id": "...", "name": "..."}` or non-200
  - `tmp_cache_path` fixture: temp path for `artist_cache.json`
  - helpers for writing review-in CSV inputs

- `tests/test_resolve_review_in.py`
  - `test_review_in_parses_chosen_rows_by_query_norm`
  - `test_review_in_uses_query_when_query_norm_missing`
  - `test_review_in_ignores_rows_without_chosen_1`
  - `test_review_in_raises_when_chosen_missing_candidate_id`
  - `test_review_in_raises_on_multiple_chosen_for_same_query_norm`

- `tests/test_resolve_batch.py`
  - `test_explicit_identifier_resolves_and_sets_source_and_reason`
  - `test_review_in_overrides_cache`
  - `test_cache_hit_resolves_without_search`
  - `test_search_zero_candidates_emits_unresolved_review_row`
  - `test_search_single_candidate_auto_resolves`
  - `test_ambiguous_exact_match_auto_picks_exact_match`
  - `test_ambiguous_exact_match_multiple_picks_best`
  - `test_ambiguous_popularity_gap_picks_top`
  - `test_ambiguous_followers_ratio_picks_top`
  - `test_ambiguous_no_auto_pick_writes_review_rows_for_each_candidate`
  - `test_duplicate_inputs_share_one_query_and_resolve_all_indices`
  - `test_cache_is_updated_only_for_auto_and_review_in_sources`

- `tests/test_resolve_cmd_csv.py`
  - `test_write_resolved_csv_has_expected_headers_and_rows`
  - `test_write_review_csv_has_expected_headers_and_serializes_top_genres`

### Optional unit test (rate-limit retry)
- `test_send_with_retry_respects_retry_after_header` using `Retry-After: 0` to avoid sleeps.

## Definition of Done
- Docs updated and linked as described.
- The plan remains decision-complete (implementer can execute without further design decisions).

## Implementation Notes (2026-02-23)
- New modules: `resolve_models.py`, `resolve_policy.py`, `resolve_spotify.py`, `resolve_batch.py`, `resolve_cache.py`.
- Interactive resolver now uses shared policy for auto-pick and shared cache helpers.
- Pytest coverage added for review-in parsing, batch resolution behavior, and CSV output contracts.
