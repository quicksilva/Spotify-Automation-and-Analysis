# spotify-tools (Codex)

CLI utilities for Spotify artist resolution and genre classification. The `playlist` and `likes` subcommands exist but are not implemented yet.

## Prerequisites
- Python 3.9+
- A Spotify Developer app (Spotify Dashboard)
  - Copy the app's Client ID
  - Add a Redirect URI (default used by this repo): `http://127.0.0.1:8765/callback`

## Setup
Set environment variable (or create a `.env` file; auto-loaded if present):
- `SPOTIFY_CLIENT_ID` (required)

Optional:
- `SPOTIFY_REDIRECT_URI` (defaults to `http://127.0.0.1:8765/callback`)
- `SPOTIFY_TOOLS_CACHE_DIR` (defaults to `.cache/spotify-tools/`)

You can also use a config file (`spotify-tools.toml` in the repo root, or pass `--config <path>`):
```toml
[spotify]
client_id = "your_client_id"
redirect_uri = "http://127.0.0.1:8765/callback"
scopes = ["user-read-private", "user-library-read", "playlist-modify-private", "playlist-modify-public"]

[app]
cache_dir = ".cache/spotify-tools"
```

Install dependencies (pick one):
```powershell
pip install -e .
```

If you use `uv`:
```powershell
uv venv
.\.venv\Scripts\Activate.ps1
uv pip install -e .
```

Dev/test dependencies:
```powershell
pip install -e .[dev]
```

With `uv`:
```powershell
uv pip install -e .[dev]
```

## Input Formats
All commands that accept `--artists` support:
- `.txt` lines (blank lines and `#` comments ignored)
- `.csv` with an `artist` or `artist_id` column (otherwise the first column is used)
- `.json` array of strings

When `artist` entries are names, the parser strips trailing parenthetical set descriptors (for example `"(SUNRISE SET)"`) and splits collaborations like `B2B`, `B3B`, `B4B`, or `W/` into individual artists.

## Usage

### Classify
`classify` resolves artists to Spotify IDs, then returns the top genre per artist (or `"unknown"`). If Spotify does not provide genres, it looks up tags from MusicBrainz.

Create an artists file, for example `artists.txt`:
```text
# IDs, URLs, URIs, or names
Radiohead
spotify:artist:1dfeR4HaWDbWqFHLkxsg1d
https://open.spotify.com/artist/4Z8W4fKeB5YxbusRsdQVPb
```

Run:
```powershell
spotify-tools classify --artists artists.txt
```

Non-interactive (fails on ambiguous/unresolvable inputs unless you also pass `--skip-unresolved`):
```powershell
spotify-tools classify --artists artists.txt --non-interactive
```

Write output JSON to a file:
```powershell
spotify-tools classify --artists artists.txt --out out/classify.json
```

### Resolve
`resolve` performs batch artist resolution and writes two CSVs: a resolved mapping file and a review file for ambiguous/unresolved entries.

Run:
```powershell
spotify-tools resolve --artists artists.txt --resolved-out out/resolved.csv --review-out out/review.csv
```

To apply manual review choices, mark the chosen row(s) in the review CSV by setting `chosen` to `1`, then re-run:
```powershell
spotify-tools resolve --artists artists.txt --resolved-out out/resolved.csv --review-out out/review.csv --review-in out/review.csv
```

## Testing
```powershell
pytest
```

## Notes
- Tokens and caches are stored under `.cache/spotify-tools/` (gitignored).
- First run opens your browser for Spotify OAuth (PKCE). The local tool listens on the configured redirect host/port.

## Codex Skills (Repo-Local)
This repo also includes Codex CLI skills under `skills/` (separate from the `spotify-tools` Python package).

- `skills/parse-artists/`: splits a lineup CSV `artist_original` column into clean per-artist rows (expands `B2B`/`B3B`/`W/`, strips trailing parenthetical set descriptors).

Run the bundled script directly:
```powershell
python skills/parse-artists/scripts/parse_artists.py --input temp/input/EDC_2016_Lineup.csv --output temp/output/EDC_2016_Lineup_parsed.csv
```

Note: `temp/` is gitignored in this repo.
