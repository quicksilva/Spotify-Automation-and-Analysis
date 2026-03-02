# Spotify Tools — Implementation Plan (CLI)

## Summary
Build a Python CLI in this repo that authenticates to Spotify via OAuth **Authorization Code + PKCE** (local browser login), then provides four capabilities:

1. **Resolve artists → Spotify IDs (at scale)**: accept a large list of artist inputs and produce a reusable mapping (plus an offline review file for ambiguous names).
2. **Classify artists → genre**: accept a list of artists and return each artist with a genre.
3. **Consolidated playlist**: given a list of artists, create a new playlist containing the **top 5 tracks** of each artist (de-duped).
4. **Liked songs per artist**: given a list of artists, show how many songs the user has liked for each artist; optionally export all liked songs grouped by artist.

Decisions already made:
- Interface: CLI
- Language/runtime: Python
- Spotify SDK: Tekore
- OAuth: PKCE local login (no client secret)
- Artist input: mixed (IDs/URLs/names) with batch-friendly resolution (`resolve`) + optional offline review for ambiguous names
- Genre output: top 1 Spotify genre; fallback `"unknown"`
- Playlist: create new playlist each run; prompt for public/private each run; de-dupe by track ID
- Top tracks market: infer from user profile country (fallback `"US"`)
- Likes attribution: count a liked track for an artist if the artist appears anywhere in the track’s artist list (incl. features)
- Detailed liked listing: write JSON file (avoid dumping huge output to terminal)
- Python tooling: `uv`
- Default playlist name: `"Artist Top 5 Mix"`
- If targeting an existing playlist later: support append (default) and `--replace` to overwrite contents

---

## Implementation Phases (Status Tracking)

Status values: `Not started` | `In progress` | `Done`

| Phase | Scope / deliverable | Status | Notes |
| --- | --- | --- | --- |
| 1. Repo + CLI skeleton | Add `pyproject.toml`, `src/spotify_tools/`, console entrypoint, config/logging scaffolding | Done | Added package metadata, CLI parser, entrypoint, and config loader. |
| 2. Auth (PKCE) + token/cache | Tekore PKCE login, local callback, refresh flow, persist token under `.cache/spotify-tools/` | Done | Implemented PKCE callback flow + refresh token persistence in `.cache/spotify-tools/token.json`. |
| 3. Artist inputs + resolution | Parse `.txt/.csv/.json`, normalize IDs/URLs/URIs, search + interactive disambiguation + caching, `--non-interactive` fail-fast | Done | Added file parsing, identifier normalization, search resolution, interactive prompt, cache file, and fail-fast behavior. |
| 3b. Resolution at scale | Add `resolve` workflow with offline review CSV, batching, and rate-limit friendly behavior | Done | Added resolve CLI with offline review CSV, batching, and search throttling. |
| 4. Command: `classify` | Fetch artist objects and emit JSON with `genre = genres[0]` else `"unknown"` | Done | Implemented classify pipeline with MusicBrainz genre lookup (Spotify PKCE no longer returns genres). `--skip-unresolved` flag added. B2B/W/ expansion in `input_artists.py`. |
| 5. Command: `playlist` | Infer market, fetch top tracks, take 5, global de-dupe, prompt visibility, create playlist, batch add, `--dry-run` | Done | Implemented playlist pipeline with configurable tracks-per-artist, top tracks caching, de-dupe with backfill, visibility prompt, and dry-run support. |
| 6. Command: `likes` | Paginate saved tracks, compute per-artist liked counts (any-artist match), optional grouped export JSON | Not started |  |
| 7. Hardening + tests + docs | Retry/429 handling, progress output, pytest unit tests, `README.md` setup + examples, `.gitignore` updates | In progress | Resolve refactor + unit tests complete; remaining items still open. |

---

## UX / CLI Surface

### Console script
Create a console script named `spotify-tools` with subcommands:

- `spotify-tools resolve --artists <path> --resolved-out <path> --review-out <path> [--review-in <path>] [--search-rps <n>]`
- `spotify-tools classify --artists <path> [--out <path>] [--non-interactive]`
- `spotify-tools playlist --artists <path> [--name <string>] [--description <string>] [--out <path>] [--dry-run] [--non-interactive]`
- `spotify-tools likes --artists <path> [--out <path>] [--list] [--list-out <path>] [--non-interactive]`

Current status: `classify` and `resolve` are implemented; `playlist` and `likes` are planned.

Common options:
- `--config <path>`: optional config file (default: `spotify-tools.toml` at repo root if present)
- `--cache-dir <path>`: token + caches (default: `.cache/spotify-tools/`)

### Artist input file formats (`--artists`)
Accept:
- `.txt`: one entry per line; ignore blanks; ignore lines starting with `#`
- `.csv`: column named `artist` preferred; else first column
- `.json`: array of strings

Each entry may be:
- Spotify artist ID: `1vCWHaC5f2uS3yhpwWbIA6`
- Spotify artist URI: `spotify:artist:...`
- Spotify artist URL: `https://open.spotify.com/artist/...`
- Plain name: `Radiohead`

Resolution behavior:
- Default: if name is ambiguous, prompt to choose from top N results (display: name, followers, genres if available).
- With `--non-interactive`: fail fast and report unresolved/ambiguous entries.
- For large inputs: prefer `spotify-tools resolve` (batch-friendly) and review ambiguous matches offline, then run downstream workflows (e.g. `classify`) using the resolved mapping.

---

## Detailed Workflow Plans
To keep this file focused, detailed plans live in separate workflow documents:

- `docs/plans/artist-resolution.md`: batch-friendly artist matching (`resolve`) including offline review CSV and rate limiting strategy.
- `docs/plans/classify-genres.md`: genre classification (`classify`) consuming resolved IDs and batching artist fetches.
- `docs/plans/resolve-refactor-and-tests.md`: concrete refactor plan for `resolve_artists_batch` + pytest unit test skeleton for `resolve`.

---

## Review Follow-ups (2026-02-23)
- Done: decomposed `resolve_artists_batch` into smaller helpers with a `BatchResolver`.
- Done: shared candidate-selection heuristics via `resolve_policy`.
- Done: added resolve workflow unit tests and CSV serialization tests.
- Details and execution steps: `docs/plans/resolve-refactor-and-tests.md`.

---

## Outputs (JSON Contracts)

All implemented commands print a JSON object to stdout. If `--out` is provided, also write the JSON to that file.

### `classify` output
```json
{
  "generated_at": "ISO-8601",
  "market": "US",
  "artists": [
    {
      "input": "Radiohead",
      "artist_id": "…",
      "name": "Radiohead",
      "genre": "alternative rock",
      "genres": ["alternative rock", "art rock"]
    }
  ],
  "unresolved": []
}
```

Genre rule:
- Genres are fetched from MusicBrainz (community tags sorted by vote count); Spotify PKCE no longer returns genre data.
- `genre = _pick_genre(genres)` — first tag not in `_GENERIC_TAGS`; falls back to `genres[0]` if all are generic, or `"unknown"` if list is empty.
- `genres` (formerly `spotify_genres`) is the full tag list from MusicBrainz.

### `playlist` output
```json
{
  "generated_at": "ISO-8601",
  "market": "US",
  "playlist": { "id": "…", "name": "Artist Top 5 Mix", "public": false, "url": "…" },
  "added_track_ids": ["…"],
  "skipped": {
    "duplicate_track_ids": ["…"],
    "unavailable_in_market": ["…"]
  },
  "per_artist": [
    {
      "artist_id": "…",
      "name": "…",
      "top_track_ids": ["…"],
      "added_track_ids": ["…"]
    }
  ]
}
```

Behavior:
- Collect top tracks per artist, take first 5, then de-dupe globally by track ID (stable order).
- Add to a **new** playlist each run (default lifecycle).
- `--dry-run` computes results but does not create playlist or add tracks.

### `likes` output
```json
{
  "generated_at": "ISO-8601",
  "artists": [
    { "artist_id": "…", "name": "…", "liked_count": 12 }
  ]
}
```

If `--list` is set:
- Write a grouped export to `--list-out` or default `liked_songs_by_artist.json`.

---

## Auth & Permissions (PKCE)

### Spotify app setup (documented in README)
- Create a Spotify Developer app
- Use `SPOTIFY_CLIENT_ID`
- Configure redirect URI, default:
  - `http://127.0.0.1:8765/callback`

### Token persistence
- Store token/refresh info at: `.cache/spotify-tools/token.json`
- Store artist resolution cache at: `.cache/spotify-tools/artist_cache.json`
- Never store a client secret (PKCE)

### Scopes
Request at login:
- `user-read-private` (profile/country market inference)
- `user-library-read` (liked tracks)
- `playlist-modify-private`
- `playlist-modify-public` (needed because playlist visibility is “ask each run”)

---

## Spotify Data / API Use (Tekore)

### Market inference
- Fetch current user profile; use `country` as `market`.
- If missing, fallback to `"US"` and log a warning.

### Command logic

#### Resolve (Artist inputs -> Spotify artist IDs)
See `docs/plans/artist-resolution.md` for the full decision-complete workflow.

#### Classify
1. Resolve artist inputs to artist IDs (recommended: run `spotify-tools resolve` first).
2. Fetch artist objects (batch where possible).
3. Emit genre classification JSON.

#### Playlist (Top 5 per artist)
1. Resolve artist IDs.
2. For each artist:
   - Fetch top tracks with `market`.
   - Take first 5 track IDs.
3. De-dupe globally by track ID.
4. Prompt user: public/private (each run).
5. Create playlist under current user.
6. Add tracks in batches of 100.
7. Emit playlist JSON summary.

#### Likes (Count and optional listing)
1. Resolve requested artist IDs.
2. Iterate through all saved tracks (pagination).
3. For each liked track:
   - Build set of artist IDs on the track.
   - For each requested artist ID present: increment count.
   - If `--list`: append track metadata into that artist’s list.
4. Emit counts JSON.
5. If `--list`: write grouped JSON to file.

Attribution rule: “Any artist on track” (includes featured artists).

---

## Reliability: Rate limits, retries, and progress
- Centralize API calls in one wrapper:
  - On HTTP 429: respect `Retry-After`, retry.
  - On transient 5xx: exponential backoff, capped retries.
- Show progress for long scans (`likes`) (e.g., tracks processed).

For large batch artist resolution, minimize per-artist network calls and prefer batching/throttling (for example, search throttling via `--search-rps` and bulk hydrate via the artists endpoint). See `docs/plans/artist-resolution.md`.

---

## Repo Structure (planned)

- `pyproject.toml` (uv-managed deps; console script entrypoint)
- `src/spotify_tools/`
  - `cli.py`
  - `config.py`
  - `auth.py`
  - `spotify_client.py`
  - `input_artists.py`
  - `resolve_artists.py`
  - `classify_cmd.py`
  - `playlist_cmd.py`
  - `likes_cmd.py`
  - `output.py`
- `tests/` (pytest)
- `examples/` (sample artist list files)

---

## Edge Cases (explicit behaviors)
- Ambiguous artist name:
  - default: prompt to choose
  - `--non-interactive`: fail with details
- Artist with no genres: output `"unknown"`
- Artist top tracks empty/unavailable in market: skip, record under `unavailable_in_market`
- Duplicate tracks across artists: only add once to playlist, record skipped duplicates
- Likes that match multiple requested artists: count for each
- Large `--list` output: always write to file, avoid huge terminal output by default

---

## Testing Plan

### Unit tests (pytest)
- Parse `.txt`, `.csv`, `.json` artist lists
- Extract/normalize artist IDs from URLs/URIs
- Resolution policy behavior (`--non-interactive` fail fast)
- De-dupe logic preserves stable order
- Likes attribution (“any artist on track”) mapping logic
- Output schema shape smoke tests

### Manual integration checks
- `spotify-tools classify --artists examples/artists.txt`
  - (planned) `spotify-tools playlist --artists examples/artists.txt --dry-run`
  - (planned) `spotify-tools likes --artists examples/artists.txt --list --list-out liked.json`

---

## Acceptance Criteria
- Can authenticate via PKCE locally and refresh tokens from cache.
- `classify` returns a deterministic genre per artist (or `"unknown"`).
- `playlist` creates a playlist and adds up to 5 tracks per artist (minus duplicates/unavailable tracks).
- `likes` reports liked counts per artist and optionally exports grouped track details.
- Clear errors for unresolved artists in non-interactive mode.
