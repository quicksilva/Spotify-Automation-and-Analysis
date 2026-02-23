# Artist Resolution (Resolve Inputs -> Spotify Artist IDs)

## Goal
Resolve a large list of artist inputs (names, IDs, URLs, URIs) into Spotify artist IDs in a way that:
- avoids a slow "prompt per artist" workflow,
- minimizes HTTP 429 (rate limiting),
- produces reusable artifacts so reruns do not require repeating work.

This workflow is intentionally split from downstream work (genre classification, playlist building, likes) so those commands can operate on known artist IDs.

## CLI (planned)
`spotify-tools resolve` reads an input artists file and writes:
- a resolved mapping file (`--resolved-out`), and
- a review file (`--review-out`) for ambiguous/unresolved items.

Command:
```text
spotify-tools resolve \
  --artists <path> \
  --resolved-out <path> \
  --review-out <path> \
  [--review-in <path>] \
  [--max-candidates 5] \
  [--search-rps 5] \
  [--auto-popularity-gap 15] \
  [--auto-follower-ratio 10]
```

Notes:
- `--search-rps` is a "speed limit" for Spotify search requests (searches per second). Lower is slower but reduces rate limiting.
- `--review-in` lets the user supply prior choices (usually by editing the review CSV and rerunning).

## Inputs
Same formats as `--artists` elsewhere:
- `.txt` one per line (ignore blanks, ignore lines starting with `#`)
- `.csv` column named `artist` preferred; else first column
- `.json` array of strings

Each item may be:
- Spotify artist ID: `A-Za-z0-9{22}`
- Spotify artist URI: `spotify:artist:<id>`
- Spotify artist URL: `https://open.spotify.com/artist/<id>`
- Plain name: `Seven Lions`

## Outputs

### Resolved mapping CSV (`--resolved-out`)
One row per input item that resolved successfully.

Columns:
- `input`: original input string
- `input_norm`: normalized input (strip + casefold)
- `artist_id`: chosen Spotify artist ID
- `artist_name`: chosen Spotify artist name
- `source`: one of `id`, `uri`, `url`, `cache`, `review_in`, `auto`
- `reason`: free text describing why it was chosen (e.g. `exact_match`, `popularity_gap`, `followers_ratio`)

### Review CSV (`--review-out`)
"One row per candidate" to make it easy to open in Excel/Sheets and filter/group by `query`.

Columns:
- `query`: original input string
- `query_norm`: normalized input (strip + casefold)
- `status`: `ambiguous` or `unresolved`
- `candidate_rank`: 1..N
- `candidate_id`
- `candidate_name`
- `followers_total`
- `popularity`
- `top_genres`: first 3 genres joined by `;`
- `chosen`: blank by default; user sets `1` for the chosen candidate row

Read rules for `--review-in`:
- For each `query_norm`, exactly one row must have `chosen == 1`.
- If none chosen, keep it unresolved/ambiguous.
- If multiple chosen, error out and list the offending `query_norm` values.

## Resolution algorithm (planned)

### Pass 0: Apply explicit identifiers
If the input is an ID/URI/URL, resolve directly via the artists endpoint. Unresolvable IDs go to review/unresolved.

### Pass 1: Apply `--review-in` mapping
If a `query_norm -> artist_id` exists, use it and record `source=review_in`.

### Pass 2: Apply cache
Use `.cache/spotify-tools/artist_cache.json` as a best-effort mapping. Record `source=cache`.

### Pass 3: Search remaining unique queries (throttled)
For each remaining unique `query_norm`:
- call Spotify search for top `--max-candidates` artist candidates,
- if 0 candidates: mark `unresolved`,
- if 1 candidate: resolve (record `source=auto`, `reason=single_candidate`),
- if multiple candidates: keep all candidates for hydration.

### Pass 4: Bulk hydrate candidate details ("wait once up front")
Collect all candidate IDs across ambiguous queries and fetch details via `GET /v1/artists?ids=...` in chunks of 50.
This is the step that fills followers/genres/popularity for the prompt/review file without "wait per artist".

### Pass 5: Auto-pick high-confidence cases
For each ambiguous query after hydration:
- If there is exactly one exact name match (case-insensitive), pick it (`reason=exact_match`).
- If there are multiple exact name matches, pick the best by (popularity, followers).
- Else pick the top candidate if it clearly beats #2 by:
  - `popularity_gap >= --auto-popularity-gap`, OR
  - `followers_ratio >= --auto-follower-ratio`.
- Otherwise write it to the review CSV.

## Rate limiting (HTTP 429) strategy
- Respect `Retry-After` (sleep then retry).
- Prefer fewer, batched requests over per-artist requests.
- Use `--search-rps` to reduce the chance of hitting 429 on large inputs.

 ## Review Follow-ups (2026-02-23)
 - Decompose `resolve_artists_batch` into smaller helpers or a small stateful class to improve modularity and testing.
 - Extract shared candidate-selection heuristics so interactive and batch resolution stay aligned.
 - Add tests that cover review-in overrides, cache hits, auto-pick thresholds, ambiguous review rows, and CSV output columns.
 - Implementation plan and test matrix: `docs/plans/resolve-refactor-and-tests.md`.
