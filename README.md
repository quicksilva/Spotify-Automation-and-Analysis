## spotify-tools

CLI utilities for Spotify workflows (artist genre classification now; playlist + likes later).

### Prerequisites
- Python 3.9+
- A Spotify Developer app (Spotify Dashboard)
  - Copy the app's Client ID
  - Add a Redirect URI (default used by this repo): `http://127.0.0.1:8765/callback`

### Setup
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

### Usage (phase 1-4)
`classify` reads a list of artists, resolves them to Spotify artist IDs, then returns the top Spotify genre per artist (or `"unknown"`).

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

Note: `playlist` and `likes` subcommands are present but not implemented yet.

Non-interactive (fails on ambiguous/unresolvable inputs):
```powershell
spotify-tools classify --artists artists.txt --non-interactive
```

Write output JSON to a file:
```powershell
spotify-tools classify --artists artists.txt --out out/classify.json
```

### Testing
```powershell
pytest
```

### Notes
- Tokens and caches are stored under `.cache/spotify-tools/` (gitignored).
- First run opens your browser for Spotify OAuth (PKCE). The local tool listens on the configured redirect host/port.

### Codex skills (repo-local)
This repo also includes Codex CLI skills under `skills/` (separate from the `spotify-tools` Python package).

- `skills/parse-artists/`: splits a lineup CSV `artist_original` column into clean per-artist rows (expands `B2B`/`B3B`/`W/`, strips trailing parenthetical set descriptors).

Run the bundled script directly:
```powershell
python skills/parse-artists/scripts/parse_artists.py --input temp/input/EDC_2016_Lineup.csv --output temp/output/EDC_2016_Lineup_parsed.csv
```

Note: `temp/` is gitignored in this repo.
