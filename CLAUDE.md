# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

`spotify-tools` is a Python 3.9+ CLI for Spotify artist classification and playlist workflows. It authenticates via OAuth PKCE (no client secret), using [Tekore](https://tekore.readthedocs.io/) as the Spotify SDK.

Implemented commands: `classify`, `resolve`, `playlist`
Planned (not started): `likes`

See `docs/PLAN.md` for full phase breakdown and JSON output contracts.

## Setup

```bash
pip install -e .
# or
uv pip install -e .
```

Copy `.env.example` to `.env` and set `SPOTIFY_CLIENT_ID`. The tool auto-loads `.env` from the working directory via `python-dotenv`.

**Environment variables:**
- `SPOTIFY_CLIENT_ID` — required
- `SPOTIFY_REDIRECT_URI` — optional, default `http://127.0.0.1:8765/callback`
- `SPOTIFY_TOOLS_CACHE_DIR` — optional, default `.cache/spotify-tools/`

**Optional TOML config** (`spotify-tools.toml` at repo root):
```toml
[spotify]
client_id = "..."
redirect_uri = "..."

[app]
cache_dir = ".cache/spotify-tools/"
```
Config priority: env vars > `[spotify]`/`[app]` TOML sections > TOML root keys.

## Common Commands

```bash
# CLI help
spotify-tools --help

# Classify artists (interactive, prompts for ambiguous names)
spotify-tools classify --artists artists.txt [--out results.json] [--non-interactive] [--skip-unresolved]

# Resolve artists to IDs at scale (batch, offline review CSV for ambiguous)
spotify-tools resolve --artists artists.txt --resolved-out resolved.csv --review-out review.csv \
  [--review-in review.csv] [--max-candidates 5] [--search-rps 5] \
  [--auto-popularity-gap 15] [--auto-follower-ratio 10]

# Create a playlist from top tracks of each artist
spotify-tools playlist --artists artists.txt [--out results.json] [--name "My Mix"] \
  [--tracks-per-artist 5] [--dry-run] [--non-interactive] [--skip-unresolved] [--refresh-tracks]

# Run tests
pytest

# Syntax check (no dependencies required)
python -c "import ast, pathlib; [ast.parse(p.read_text(encoding='utf-8')) for p in pathlib.Path('src').rglob('*.py')]; print('ok')"
```

Global flags: `--config <path>`, `--cache-dir <path>`, `--verbose`.

## Architecture

### Request flow

```
cli.py (argparse + dispatch)
  └─ loads AppConfig (config.py)
  └─ authenticates (auth.py → .cache/spotify-tools/token.json)
  └─ creates Spotify client (spotify_client.py, tekore)
  └─ dispatches to command runner:
       classify_cmd.py  →  resolve_artists.py (interactive)
       resolve_cmd.py   →  resolve_batch.py   (batch)
       playlist_cmd.py  →  resolve_artists.py (interactive) + spotify_api.py (top tracks, playlist creation)
```

### Artist input parsing (`input_artists.py`)

Accepts `.txt` (one per line, `#` comments), `.csv` (column `artist` preferred, then `artist_id`, then first column), or `.json` (array of strings). Each entry may be a Spotify artist ID (22-char alphanumeric), URI (`spotify:artist:...`), URL (`open.spotify.com/artist/...`), or plain name.

Before resolution, `expand_artist_inputs()` pre-processes plain names: it strips trailing set descriptors (e.g. `(SUNRISE SET)`, `(B2B SET)`) and splits B2B/B3B/B4B/W/ collaboration strings into individual artist names, preserving the original input in the `original_map` for traceability in the output.

### Two resolution pipelines

Both pipelines share: `resolve_models.py` (dataclasses), `resolve_cache.py` (JSON name→ID cache at `artist_cache.json`), `resolve_policy.py` (auto-pick heuristics: exact name match, popularity gap, follower ratio), `resolve_spotify.py` (raw API calls: search, hydrate, retry/rate-limit).

**Interactive pipeline** (`resolve_artists.py`) — used by `classify`:
- Per-artist: check cache → search → auto-pick → interactive terminal prompt for ambiguous names.
- `--non-interactive`: raises `ResolutionError` on ambiguity.

**Batch pipeline** (`resolve_batch.py` / `BatchResolver`) — used by `resolve`:
- Processes all inputs: apply `--review-in` CSV choices → cache hits → search (rate-throttled) → bulk hydrate ambiguous → auto-pick heuristics → emit review CSV rows for anything still ambiguous.
- Run `resolve` first, fill in the `chosen` column (set to `1`), then re-run `resolve --review-in` to feed choices back.

### Key files

| File | Role |
|---|---|
| `cli.py` | Argument parser, config load, auth, command dispatch |
| `config.py` | `AppConfig` dataclass, env/TOML config loading |
| `auth.py` | PKCE OAuth flow (localhost callback server), token persistence |
| `spotify_client.py` | Tekore client factory, market detection |
| `input_artists.py` | File parsing, identifier normalization |
| `resolve_artists.py` | Interactive resolution (for `classify`) |
| `resolve_batch.py` | Batch resolution class `BatchResolver` (for `resolve`) |
| `resolve_cmd.py` | `resolve` runner + CSV serialization |
| `resolve_models.py` | Shared dataclasses (`ArtistCandidate`, `ResolvedMappingRow`, etc.) |
| `resolve_policy.py` | `auto_pick_candidate`, `normalize_input` |
| `resolve_cache.py` | JSON cache load/save |
| `resolve_spotify.py` | Raw Spotify API: search, hydrate (imports shared helpers from `spotify_api.py`) |
| `spotify_api.py` | General Spotify API helpers: `RateLimiter`, `send_with_retry`, `fetch_top_tracks`, `create_playlist`, `add_tracks_to_playlist` |
| `classify_cmd.py` | `classify` runner: resolves → fetches genres from MusicBrainz |
| `playlist_cmd.py` | `playlist` runner: resolves → fetches top tracks → de-dupes → creates playlist |
| `musicbrainz.py` | MusicBrainz genre/tag lookup via `httpx`; rate-limited at 1 RPS |
| `output.py` | `emit_json`: print to stdout + optional file |

## Conventions

- Implement phases in the order defined in `docs/PLAN.md`.
- Cache and token files live under `.cache/spotify-tools/` (gitignored). Never log or commit tokens.
- OAuth is PKCE-only — no client secret anywhere.
- `classify` genre source: MusicBrainz (Spotify PKCE no longer returns genre data). Genres are MusicBrainz tags sorted by community vote count.
- `classify` genre rule: `genre = _pick_genre(genres)` — returns the first tag not in `_GENERIC_TAGS` (e.g. `"electronic"`, `"seen live"`), falling back to `genres[0]` if all are generic, or `"unknown"` if the list is empty.
- `classify --skip-unresolved`: silently skips artists that cannot be resolved (implies `--non-interactive`). Without this flag, `--non-interactive` raises an error on the first unresolvable artist.
- `resolve` review CSV: set `chosen = 1` on the correct candidate row to feed back via `--review-in`.
- Python 3.9 compatibility: use `_dataclass_compat` (in `resolve_models.py`) when adding new `slots=True` dataclasses; use `from __future__ import annotations` at the top of every module.
