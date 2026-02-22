---
name: parse-artists
description: Split and clean artist names from lineup CSVs by expanding collaborations (B2B/B3B/W/) into separate rows and removing trailing set descriptors in parentheses. Use when you need to normalize an `artist_original` column into a clean `artist` column for Spotify lookups, de-duping, or analysis.
---

# Parse Artists

## Quick start

Run the bundled parser and write a new CSV that adds an `artist` column and expands collaborations into separate rows:

```bash
python scripts/parse_artists.py --input <input.csv> --output <output.csv>
```

If `--output` is omitted, write `<input>_parsed.csv` next to the input file.

## What the parser does

- Split `artist_original` on collaboration markers (case-insensitive): `B2B`, `B3B`, … `B<n>B`, and `W/`.
- Strip trailing parenthetical descriptors repeatedly (only at the end), e.g. `"(SUNRISE SET)"`, `"(DJ SET)"`, `"(IN THE ROUND)"`.
- Keep every other column the same and duplicate it onto each split row (e.g. `priority` stays attached).
- Insert `artist` immediately after `artist_original` if it is missing.

## Notes / customization

- Avoid splitting on `&`, `x`, `vs`, `feat`, etc. unless you explicitly want to treat those as separate artists.
- Edit `scripts/parse_artists.py` and adjust `_SEP_RE` / stripping logic if your input uses different separators or non-trailing annotations.
