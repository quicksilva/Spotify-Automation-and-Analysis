from __future__ import annotations

import csv
import json
from pathlib import Path
import re

# Trailing set descriptors: "(SUNRISE SET)", "(B2B SET)", etc.
_SET_SUFFIX = re.compile(r"\s*\([^)]+\)\s*$")
# Collaboration separators: B2B, B3B, B4B, W/
_COLLAB_SEP = re.compile(r"\s+(?:b\db|w/)\s+", re.IGNORECASE)

ARTIST_ID_PATTERN = re.compile(r"^[A-Za-z0-9]{22}$")
ARTIST_URI_PATTERN = re.compile(r"^spotify:artist:([A-Za-z0-9]{22})$", re.IGNORECASE)
ARTIST_URL_PATTERN = re.compile(
    r"^(?:https?://)?open\.spotify\.com/artist/([A-Za-z0-9]{22})(?:[/?].*)?$",
    re.IGNORECASE,
)


def expand_artist_inputs(
    raw_inputs: list[str],
) -> tuple[list[str], dict[str, str]]:
    """Strip set suffixes and split B2B/W/ names into individual artists.

    Inputs that are Spotify IDs, URIs, or URLs are passed through unchanged
    (they have no ambiguous B2B structure).

    Returns
    -------
    search_inputs:
        Individual artist names/identifiers to pass to the resolver.
    original_map:
        Mapping of search_name -> original lineup string for traceability.
        Where the same search name arises from multiple originals, the first
        occurrence wins.
    """
    search_inputs: list[str] = []
    original_map: dict[str, str] = {}

    for raw in raw_inputs:
        # Spotify identifiers pass through as-is — no set suffix or B2B applies
        if parse_artist_identifier(raw) is not None:
            search_inputs.append(raw)
            original_map.setdefault(raw, raw)
            continue

        stripped = _SET_SUFFIX.sub("", raw).strip()
        parts = _COLLAB_SEP.split(stripped)
        individuals = [p.strip() for p in parts if p.strip()]
        for individual in individuals:
            search_inputs.append(individual)
            original_map.setdefault(individual, raw)

    return search_inputs, original_map


def load_artist_inputs(path: str | Path) -> list[str]:
    input_path = Path(path)
    if not input_path.exists():
        raise ValueError(f"Artists file not found: {input_path}")

    extension = input_path.suffix.lower()
    if extension == ".txt":
        return _load_txt(input_path)
    if extension == ".csv":
        return _load_csv(input_path)
    if extension == ".json":
        return _load_json(input_path)
    raise ValueError("Unsupported artists file extension. Use .txt, .csv, or .json.")


def parse_artist_identifier(value: str) -> str | None:
    parsed = parse_artist_identifier_with_source(value)
    return parsed[0] if parsed else None


def parse_artist_identifier_with_source(value: str) -> tuple[str, str] | None:
    normalized = value.strip()
    if not normalized:
        return None
    if ARTIST_ID_PATTERN.fullmatch(normalized):
        return normalized, "id"

    uri_match = ARTIST_URI_PATTERN.fullmatch(normalized)
    if uri_match:
        return uri_match.group(1), "uri"

    url_match = ARTIST_URL_PATTERN.fullmatch(normalized)
    if url_match:
        return url_match.group(1), "url"

    return None


def _load_txt(path: Path) -> list[str]:
    results: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        results.append(line)
    return results


def _load_csv(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    if not rows:
        return []

    header = [column.strip().lower() for column in rows[0]]
    if "artist" in header:
        artist_index = header.index("artist")
        return [
            row[artist_index].strip()
            for row in rows[1:]
            if len(row) > artist_index and row[artist_index].strip()
        ]
    if "artist_id" in header:
        artist_id_index = header.index("artist_id")
        return [
            row[artist_id_index].strip()
            for row in rows[1:]
            if len(row) > artist_id_index and row[artist_id_index].strip()
        ]

    return [row[0].strip() for row in rows if row and row[0].strip()]


def _load_json(path: Path) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not all(isinstance(item, str) for item in payload):
        raise ValueError("JSON artists file must be an array of strings.")
    return [item.strip() for item in payload if item.strip()]
