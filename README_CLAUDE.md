# spotify-tools

A Python CLI for Spotify artist classification and playlist workflows. Authenticates via **OAuth PKCE** (no client secret required), powered by the [Tekore](https://tekore.readthedocs.io/) Spotify SDK.

## Commands

| Command | Status | Description |
|---|---|---|
| `classify` | ✅ Done | Resolve artists and return each one's primary Spotify genre |
| `resolve` | ✅ Done | Batch-resolve artist names → Spotify IDs with offline review support |
| `playlist` | ✅ Done | Build a playlist of top N tracks per artist (configurable, default 5) |
| `likes` | 🔜 Planned | Count and export liked songs by artist |

---

## Prerequisites

### 1. Python

Requires **Python 3.9 or later**.

### 2. Spotify Developer App

You need a free Spotify Developer account and a registered app to get a client ID.

1. Go to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)
2. Create a new app
3. In the app settings, add the following **Redirect URI**:
   ```
   http://127.0.0.1:8765/callback
   ```
4. Copy the **Client ID** (you do not need the client secret)

---

## Installation

```bash
# Install the package in editable mode (recommended for development)
pip install -e .

# Or using uv (faster alternative to pip)
uv pip install -e .
```

---

## Configuration

### Option A: Environment file (recommended)

Copy `.env.example` to `.env` and fill in your client ID:

```bash
cp .env.example .env
```

```env
SPOTIFY_CLIENT_ID=your_client_id_here

# Optional — defaults shown below
# SPOTIFY_REDIRECT_URI=http://127.0.0.1:8765/callback
# SPOTIFY_TOOLS_CACHE_DIR=.cache/spotify-tools/
```

The `.env` file is loaded automatically from your working directory.

### Option B: TOML config file

Create `spotify-tools.toml` at the repo root:

```toml
[spotify]
client_id = "your_client_id_here"
redirect_uri = "http://127.0.0.1:8765/callback"

[app]
cache_dir = ".cache/spotify-tools/"
```

### Configuration priority

Environment variables take precedence over the TOML file.

| Setting | Env var | TOML key |
|---|---|---|
| Client ID | `SPOTIFY_CLIENT_ID` | `spotify.client_id` |
| Redirect URI | `SPOTIFY_REDIRECT_URI` | `spotify.redirect_uri` |
| Cache directory | `SPOTIFY_TOOLS_CACHE_DIR` | `app.cache_dir` |

---

## Authentication

On first run, the tool opens your browser to log in with Spotify. After you approve, it saves a refresh token to `.cache/spotify-tools/token.json` and uses it automatically on future runs.

- Uses **OAuth Authorization Code + PKCE** — no client secret needed
- Token is refreshed automatically
- To force a re-login, delete `.cache/spotify-tools/token.json`

---

## Artist Input Files

All commands accept an `--artists` flag pointing to a file in any of these formats:

### `.txt` — one artist per line

```
# This is a comment, it's ignored
Radiohead
Björk
1vCWHaC5f2uS3yhpwWbIA6
```

Lines starting with `#` and blank lines are skipped.

### `.csv` — spreadsheet format

The tool looks for a column named `artist` (preferred), then `artist_id`, then falls back to the first column.

```csv
artist,other_data
Radiohead,rock
Björk,experimental
```

### `.json` — JSON array of strings

```json
["Radiohead", "Björk", "1vCWHaC5f2uS3yhpwWbIA6"]
```

### Supported identifier formats

Each entry in your file can be any of:

| Format | Example |
|---|---|
| Plain name | `Radiohead` |
| Spotify artist ID (22 chars) | `4Z8W4fkeB5StFmgYMO4zFP` |
| Spotify URI | `spotify:artist:4Z8W4fkeB5StFmgYMO4zFP` |
| Spotify URL | `https://open.spotify.com/artist/4Z8W4fkeB5StFmgYMO4zFP` |

### Festival / lineup name expansion

Plain-text entries are pre-processed before resolution:

- **Set suffixes** are stripped: `Bicep (LIVE SET)` → `Bicep`
- **B2B / W/ collaborations** are split into individual artists:
  - `Fisher B2B Chris Lake` → `Fisher`, `Chris Lake`
  - `Four Tet W/ Thom Yorke` → `Four Tet`, `Thom Yorke`
  - Supports B2B, B3B, B4B, and W/ separators (case-insensitive)

The original lineup string is preserved in the output's `input` field for traceability.

---

## Commands

### `classify` — Get artist genres

Resolves each artist name to a Spotify artist, then looks up their primary genre.

```bash
spotify-tools classify --artists artists.txt

# Save output to a file
spotify-tools classify --artists artists.txt --out results.json

# Fail immediately on ambiguous names instead of prompting
spotify-tools classify --artists artists.txt --non-interactive

# Skip artists that cannot be resolved (warn and continue)
spotify-tools classify --artists artists.txt --skip-unresolved
```

**Output (printed to stdout and optionally saved to `--out`):**

```json
{
  "generated_at": "2026-02-28T12:00:00+00:00",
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

**Genre source:** Genres are fetched from [MusicBrainz](https://musicbrainz.org/) (community-curated tags, sorted by vote count), because Spotify's PKCE API no longer returns genre data.

**Genre rule:** `genre` is the first non-generic tag from MusicBrainz (skipping overly broad tags like `"electronic"` or `"seen live"`), falling back to the top tag if all are generic, or `"unknown"` if no tags are found.

---

### `resolve` — Batch-resolve artists to Spotify IDs

Designed for large lists. Processes all artists, auto-picks confident matches, and writes a **review CSV** for anything ambiguous — so you can check names offline before running `classify`.

```bash
spotify-tools resolve \
  --artists artists.txt \
  --resolved-out resolved.csv \
  --review-out review.csv
```

**Feeding back your review choices:**

1. Open `review.csv` in Excel or any spreadsheet editor
2. For each group of candidates, set `chosen = 1` on the correct row
3. Re-run with `--review-in` to incorporate your choices:

```bash
spotify-tools resolve \
  --artists artists.txt \
  --resolved-out resolved.csv \
  --review-out review.csv \
  --review-in review.csv
```

**Advanced options:**

| Flag | Default | Description |
|---|---|---|
| `--max-candidates` | `5` | How many search results to consider per artist |
| `--search-rps` | `5.0` | Search requests per second (rate limiting) |
| `--auto-popularity-gap` | `15` | Auto-pick if the top candidate is at least this much more popular |
| `--auto-follower-ratio` | `10.0` | Auto-pick if top candidate has this many times more followers |

**Resolved output (`--resolved-out`):**

```csv
input,input_norm,artist_id,artist_name,source,reason
Radiohead,radiohead,4Z8W4fkeB5StFmgYMO4zFP,Radiohead,search,exact_name_match
```

**Review output (`--review-out`):**

```csv
query,query_norm,status,candidate_rank,candidate_id,candidate_name,followers_total,popularity,top_genres,chosen
The National,the national,ambiguous,1,..id..,The National,1234567,72,indie rock;chamber pop,
The National,the national,ambiguous,2,..id..,The National (other),12345,20,pop,
```

---

### `playlist` — Build a top-tracks playlist

Creates a new Spotify playlist containing the top N tracks from each artist. Tracks are de-duplicated globally (if two artists share a track, it only appears once). When a duplicate is removed, the tool backfills from the artist's remaining top tracks to get as close to N as possible.

```bash
# Basic usage (creates playlist interactively, asks public/private)
spotify-tools playlist --artists artists.txt

# Dry run — compute everything but don't create the playlist
spotify-tools playlist --artists artists.txt --dry-run

# Custom track count and playlist name
spotify-tools playlist --artists artists.txt --tracks-per-artist 3 --name "My Top 3 Mix"

# Non-interactive (skips unresolved artists, defaults to private)
spotify-tools playlist --artists artists.txt --non-interactive --skip-unresolved

# Force re-fetch top tracks (bypass cache)
spotify-tools playlist --artists artists.txt --refresh-tracks
```

**Options:**

| Flag | Default | Description |
|---|---|---|
| `--name` | `"Artist Top {n} Mix"` | Playlist name |
| `--description` | Auto-generated | Playlist description |
| `--tracks-per-artist` | `5` | Number of top tracks per artist |
| `--out` | Auto-generated path | Output JSON file path |
| `--dry-run` | off | Compute results without creating a playlist |
| `--non-interactive` | off | No prompts; defaults to private visibility |
| `--skip-unresolved` | off | Warn and skip unresolved artists (implies `--non-interactive`) |
| `--refresh-tracks` | off | Bypass top tracks cache and re-fetch from Spotify |

**Output:**

```json
{
  "generated_at": "2026-03-01T12:00:00+00:00",
  "market": "US",
  "playlist": {
    "id": "...",
    "name": "Artist Top 5 Mix",
    "public": false,
    "url": "https://open.spotify.com/playlist/..."
  },
  "added_track_ids": ["..."],
  "skipped": {
    "duplicate_track_ids": ["..."],
    "unavailable_in_market": ["..."]
  },
  "per_artist": [
    {
      "artist_id": "...",
      "name": "...",
      "top_track_ids": ["..."],
      "added_track_ids": ["..."]
    }
  ],
  "unresolved": []
}
```

When `--dry-run` is used, `"playlist"` is `null` (everything else is populated normally).

**Top tracks cache:** Fetched top tracks are cached to `.cache/spotify-tools/top_tracks_cache.json` to avoid re-fetching on retry. Use `--refresh-tracks` to bypass.

---

## Global Flags

These flags work with all commands:

```bash
--config <path>      # Path to TOML config file
--cache-dir <path>   # Override the cache/token directory
--verbose            # Enable debug logging
```

---

## Cache Files

All cache files live under `.cache/spotify-tools/` (gitignored):

| File | Contents |
|---|---|
| `token.json` | OAuth refresh token — do not share or commit |
| `artist_cache.json` | Resolved name → Spotify ID mappings (speeds up repeat runs) |
| `top_tracks_cache.json` | Cached top tracks per artist (avoids re-fetching on retry) |

---

## Recommended Workflow for Large Artist Lists

1. **Resolve first** (batch-safe, rate-limited):
   ```bash
   spotify-tools resolve --artists artists.txt --resolved-out resolved.csv --review-out review.csv
   ```

2. **Review ambiguous matches** — open `review.csv`, set `chosen = 1` on correct rows

3. **Feed choices back**:
   ```bash
   spotify-tools resolve --artists artists.txt --resolved-out resolved.csv --review-out review.csv --review-in review.csv
   ```

4. **Classify using the resolved CSV** (no ambiguity prompts needed):
   ```bash
   spotify-tools classify --artists resolved.csv --out results.json --non-interactive
   ```

---

## Architecture

```
CLI entry point (cli.py)
  ├── Loads config (config.py)        ← env vars / TOML
  ├── Authenticates (auth.py)         ← PKCE OAuth, token cache
  ├── Creates Spotify client          ← via Tekore SDK
  │
  ├── classify command
  │     └── classify_cmd.py
  │           ├── input_artists.py    ← parse file, normalize IDs, expand B2B/W/
  │           ├── resolve_artists.py  ← interactive resolution
  │           └── musicbrainz.py      ← fetch genres (MusicBrainz tags)
  │
  ├── resolve command
  │     └── resolve_cmd.py
  │           ├── input_artists.py    ← parse file, normalize IDs
  │           ├── resolve_batch.py    ← BatchResolver (rate-limited)
  │           ├── resolve_policy.py   ← auto-pick heuristics
  │           ├── resolve_spotify.py  ← raw API: search + hydrate
  │           ├── resolve_cache.py    ← JSON name→ID cache
  │           └── resolve_models.py   ← shared dataclasses
  │
  └── playlist command
        └── playlist_cmd.py
              ├── input_artists.py    ← parse file, normalize IDs, expand B2B/W/
              ├── resolve_artists.py  ← interactive resolution
              └── spotify_api.py      ← top tracks, playlist creation, shared helpers
```

---

## Development

### Run tests

```bash
pytest
```

### Verify syntax without running code

```bash
python -c "import ast, pathlib; [ast.parse(p.read_text(encoding='utf-8')) for p in pathlib.Path('src').rglob('*.py')]; print('ok')"
```

### Project layout

```
spotify-tools/
├── src/
│   └── spotify_tools/
│       ├── cli.py                  # CLI entry point, argument parsing
│       ├── config.py               # AppConfig, env/TOML loading
│       ├── auth.py                 # PKCE OAuth flow, token persistence
│       ├── spotify_client.py       # Tekore client factory, market detection
│       ├── input_artists.py        # File parsing, identifier normalization
│       ├── classify_cmd.py         # classify runner (resolves + MusicBrainz genres)
│       ├── musicbrainz.py          # MusicBrainz genre/tag lookup
│       ├── resolve_cmd.py          # resolve runner + CSV serialization
│       ├── resolve_artists.py      # Interactive resolution (for classify)
│       ├── resolve_batch.py        # Batch resolution class (for resolve)
│       ├── resolve_models.py       # Shared dataclasses
│       ├── resolve_policy.py       # auto_pick_candidate heuristics
│       ├── resolve_cache.py        # JSON artist cache load/save
│       ├── resolve_spotify.py      # Raw Spotify API: search, hydrate
│       ├── spotify_api.py          # General Spotify API: retry, rate limit, top tracks, playlists
│       ├── playlist_cmd.py         # playlist runner (resolves + top tracks + de-dupe)
│       └── output.py               # emit_json: stdout + optional file
├── tests/                          # pytest unit tests
├── docs/
│   └── PLAN.md                     # Full implementation plan and phase status
├── pyproject.toml                  # Package metadata and dependencies
├── .env.example                    # Environment variable template
└── spotify-tools.toml              # Optional TOML config (not committed)
```

---

## Dependencies

| Package | Purpose |
|---|---|
| `tekore` | Spotify Web API SDK |
| `httpx` | HTTP client for MusicBrainz genre lookup |
| `python-dotenv` | Auto-load `.env` files |
| `tomli` | TOML config parsing (Python < 3.11 only) |

Install dev dependencies with:

```bash
pip install -e ".[dev]"
```
