from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def emit_json(payload: dict[str, Any], out_path: str | None) -> None:
    serialized = json.dumps(payload, indent=2, ensure_ascii=True)
    print(serialized)

    if out_path:
        output_path = Path(out_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(serialized + "\n", encoding="utf-8")
