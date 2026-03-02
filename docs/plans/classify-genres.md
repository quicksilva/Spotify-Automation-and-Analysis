# Genre Classification (Classify Spotify Artists -> Genre)

## Goal
Given resolved Spotify artist IDs, fetch each artist's genres and emit the `classify` JSON contract:
- `genre`: first non-generic MusicBrainz tag, else `"unknown"`,
- `genres`: full MusicBrainz tag list (sorted by community vote count),
- plus `generated_at`, `market`, and `unresolved`.

## Genre source: MusicBrainz

Spotify's PKCE API no longer returns genre data. Genres are fetched from the
[MusicBrainz Web Service](https://musicbrainz.org/doc/MusicBrainz_API) by searching
for the artist name (`GET /ws/2/artist/?query=<name>&limit=1`).

- Only results with a confidence score ≥ 90 are accepted.
- Tags are sorted by community vote count (descending).
- Rate-limited to 1 request/second to respect MusicBrainz's guidelines.
- Implemented in `musicbrainz.py` via `httpx`.

## Genre pick rule (`_pick_genre`)

Some MusicBrainz tags are too broad to be useful as a primary genre label.
The `_GENERIC_TAGS` set (in `classify_cmd.py`) currently contains:

```python
{"electronic", "dance and electronica", "seen live", "best of", "many names"}
```

`_pick_genre(genres)` returns:
1. The first tag **not** in `_GENERIC_TAGS`.
2. Falls back to `genres[0]` if every tag is generic.
3. Returns `"unknown"` if the list is empty.

## Input expansion (B2B / W/ / set suffixes)

Before resolution, `expand_artist_inputs()` in `input_artists.py` pre-processes
plain-text names:

- Strips trailing set descriptors: `Bicep (LIVE SET)` → `Bicep`
- Splits B2B/B3B/B4B/W/ collaborations: `Fisher B2B Chris Lake` → `["Fisher", "Chris Lake"]`

The original lineup string is preserved in `original_map` and echoed back as
`"input"` in each output row.

## CLI

```bash
# Interactive (prompts on ambiguous names)
spotify-tools classify --artists artists.txt --out results.json

# Fail on first unresolvable artist
spotify-tools classify --artists artists.txt --non-interactive

# Skip unresolvable artists, continue (implies --non-interactive)
spotify-tools classify --artists artists.txt --skip-unresolved
```

Recommended two-step flow for large inputs:
1. `spotify-tools resolve --artists <input> --resolved-out resolved.csv --review-out review.csv`
2. `spotify-tools classify --artists resolved.csv --out <output.json> --non-interactive`

## Output JSON

```json
{
  "generated_at": "ISO-8601",
  "market": "US",
  "artists": [
    {
      "input": "Radiohead",
      "artist_id": "4Z8W4fkeB5StFmgYMO4zFP",
      "name": "Radiohead",
      "genre": "alternative rock",
      "genres": ["alternative rock", "art rock", "oxford indie"]
    }
  ],
  "unresolved": []
}
```

Fields:
- `generated_at` — UTC ISO-8601 timestamp
- `market` — from user profile country, fallback `"US"`
- `artists[]` — `{ input, artist_id, name, genre, genres }`
  - `genre` — single primary genre string
  - `genres` — full MusicBrainz tag list
- `unresolved[]` — original input strings not resolved to a Spotify ID
