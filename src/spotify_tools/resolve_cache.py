from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from spotify_tools.resolve_policy import normalize_input


def load_cache(cache_path: Path) -> dict[str, str]:
    if not cache_path.exists():
        return {}
    try:
        payload: Any = json.loads(cache_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    cache: dict[str, str] = {}
    for key, value in payload.items():
        if isinstance(key, str) and isinstance(value, str):
            key_norm = normalize_input(key)
            value_norm = value.strip()
            if key_norm and value_norm:
                cache[key_norm] = value_norm
    return cache


def save_cache(cache_path: Path, cache: dict[str, str]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")
