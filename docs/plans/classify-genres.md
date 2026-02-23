# Genre Classification (Classify Spotify Artists -> Genre)

## Goal
Given resolved Spotify artist IDs, fetch each artist's genres and emit the existing `classify` JSON contract:
- `genre`: first Spotify genre if present, else `"unknown"`,
- `spotify_genres`: full genre list,
- plus `generated_at`, `market`, and `unresolved`.

This workflow should be fast and predictable once artist IDs are known.

## CLI (planned)
Recommended two-step flow for large inputs:
1) `spotify-tools resolve --artists <input> --resolved-out resolved.csv --review-out review.csv`
2) `spotify-tools classify --resolved-in resolved.csv --out <output.json>`

For backwards compatibility, `classify --artists <path>` may continue to do resolution inline, but the preferred large-batch UX is to resolve first.

## Input: resolved mapping CSV (`--resolved-in`)
`--resolved-in` consumes the `--resolved-out` CSV produced by `spotify-tools resolve`.

Required columns:
- `input` (original input string)
- `artist_id`

Optional columns (if present they may be echoed back):
- `artist_name`
- `source`
- `reason`

## Fetch strategy (planned)
To keep runs fast and avoid rate limits:
- fetch artist details in batches using the artists endpoint (`GET /v1/artists?ids=...`) in chunks of 50 IDs,
- derive `genre` and `spotify_genres` from the returned artist objects.

## Output JSON
Unchanged from the current contract in `docs/PLAN.md`:
- `generated_at` (UTC ISO-8601)
- `market` (from user profile country, fallback `US`)
- `artists[]`: `{ input, artist_id, name, genre, spotify_genres }`
- `unresolved[]`: input strings that were not resolved to an ID

