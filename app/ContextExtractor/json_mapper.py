from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any


class JsonMapper:
    """
    Serialize extracted context objects into JSON files.
    """

    def to_dict(self, obj: Any) -> Any:
        if is_dataclass(obj):
            return asdict(obj)

        if isinstance(obj, list):
            return [self.to_dict(item) for item in obj]

        if isinstance(obj, dict):
            return {key: self.to_dict(value) for key, value in obj.items()}

        return obj

    def write(self, obj: Any, output_path: str | Path) -> None:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        payload = self.to_dict(obj)

        with path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

    def read(self, input_path: str | Path) -> Any:
        path = Path(input_path)

        with path.open("r", encoding="utf-8") as f:
            return json.load(f)