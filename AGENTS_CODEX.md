# Codex Agent Notes

Repo-specific conventions and quick commands for this project.

## Project Snapshot
- Name: `spotify-tools` (Python CLI)
- Code root: `src/spotify_tools/`
- Plan: `docs/PLAN.md`

## Environment
- Required env var: `SPOTIFY_CLIENT_ID`
- Optional env vars:
  - `SPOTIFY_REDIRECT_URI` (default `http://127.0.0.1:8765/callback`)
  - `SPOTIFY_TOOLS_CACHE_DIR` (default `.cache/spotify-tools/`)

Editable install:
- `pip install -e .`
- Or with uv: `uv pip install -e .`

## Common Commands
- Help: `spotify-tools --help`
- Classify: `spotify-tools classify --artists artists.txt`
- Resolve (batch + review output): `spotify-tools resolve --artists artists.txt --resolved-out out/resolved.csv --review-out out/review.csv`
- Resolve (apply review choices): `spotify-tools resolve --artists artists.txt --resolved-out out/resolved.csv --review-out out/review.csv --review-in out/review.csv`
- Syntax check (no deps required): `python -c "import ast, pathlib; [ast.parse(p.read_text(encoding='utf-8')) for p in pathlib.Path('src').rglob('*.py')]; print('ok')"`

## Conventions
- Keep changes minimal and scoped to the current phase in `docs/PLAN.md`.
- Never add secrets or tokens to git-tracked files.
- Cache/token files live under `.cache/spotify-tools/` (gitignored).
- Prefer ASCII in new docs unless the file already uses Unicode.

## Safety Notes
- OAuth uses a localhost callback with the configured redirect URI.
- Do not log or print access/refresh tokens.
