# Agent Instructions

This file documents repo-specific conventions and commands for working on this project.

## Overview
- Project: `spotify-tools` (Python CLI)
- Code: `src/spotify_tools/`
- Plan: `docs/PLAN.md`

## Setup
- Required env var: `SPOTIFY_CLIENT_ID`
- Optional env vars:
  - `SPOTIFY_REDIRECT_URI` (default `http://127.0.0.1:8765/callback`)
  - `SPOTIFY_TOOLS_CACHE_DIR` (default `.cache/spotify-tools/`)

Install (editable):
- `pip install -e .`
- Or with uv: `uv pip install -e .`

## Common Commands
- Help: `spotify-tools --help`
- Classify: `spotify-tools classify --artists artists.txt`
- Resolve (batch, offline review): `spotify-tools resolve --artists artists.txt --resolved-out out/resolved.csv --review-out out/review.csv`
- Resolve (apply review choices): `spotify-tools resolve --artists artists.txt --resolved-out out/resolved.csv --review-out out/review.csv --review-in out/review.csv`
- Syntax check (no deps required): `python -c "import ast, pathlib; [ast.parse(p.read_text(encoding='utf-8')) for p in pathlib.Path('src').rglob('*.py')]; print('ok')"`

## Conventions
- Keep changes minimal and focused per phase in `docs/PLAN.md`.
- Avoid introducing secrets or tokens into git-tracked files.
- Cache/token files live under `.cache/spotify-tools/` (gitignored).
- Prefer ASCII content in new docs unless the file already uses Unicode.

## Safety Notes
- OAuth flow uses a localhost callback based on the configured redirect URI.
- Do not log or print access/refresh tokens.
