import argparse
import csv
import re
from pathlib import Path


_SEP_RE = re.compile(r"\s+(?:B\d+B|W/)\s+", re.IGNORECASE)
_TRAILING_PARENS_RE = re.compile(r"\s*\([^)]*\)\s*$")
_WHITESPACE_RE = re.compile(r"\s{2,}")


def _strip_trailing_parens(text: str) -> str:
    value = text.strip()
    while True:
        stripped = _TRAILING_PARENS_RE.sub("", value).strip()
        if stripped == value:
            return _WHITESPACE_RE.sub(" ", stripped)
        value = stripped


def parse_artists(artist_original: str) -> list[str]:
    base = _strip_trailing_parens(artist_original)
    parts = [_strip_trailing_parens(p) for p in _SEP_RE.split(base) if p.strip()]
    return parts or [base]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Parse a lineup CSV by splitting B2B/B3B/W/ into separate rows and stripping "
            "trailing set descriptors like '(Sunrise Set)'."
        )
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Input CSV path (must include an artist_original column)",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output CSV path (default: <input> with _parsed suffix)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    in_path = Path(args.input)
    out_path = Path(args.output) if args.output else in_path.with_name(f"{in_path.stem}_parsed{in_path.suffix}")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with in_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise SystemExit("Input CSV has no header row.")
        if "artist_original" not in reader.fieldnames:
            raise SystemExit("Input CSV is missing required column: artist_original")

        fieldnames = list(reader.fieldnames)
        if "artist" not in fieldnames:
            insert_at = fieldnames.index("artist_original") + 1
            fieldnames.insert(insert_at, "artist")

        with out_path.open("w", encoding="utf-8", newline="") as out_f:
            writer = csv.DictWriter(out_f, fieldnames=fieldnames)
            writer.writeheader()
            for row in reader:
                artist_original = (row.get("artist_original") or "").strip()
                if not artist_original:
                    row["artist"] = ""
                    writer.writerow(row)
                    continue

                for artist in parse_artists(artist_original):
                    out_row = dict(row)
                    out_row["artist"] = artist
                    writer.writerow(out_row)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
