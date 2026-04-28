from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from .models import CodeSpan, ContractFieldFact


def line_span(lines: list[str], start_index: int, end_index: int | None = None) -> CodeSpan:
    end_index = start_index if end_index is None else end_index
    start_line = start_index + 1
    end_line = end_index + 1
    end_col = len(lines[end_index]) if 0 <= end_index < len(lines) else None
    return CodeSpan(start_line=start_line, start_col=0, end_line=end_line, end_col=end_col)


def slice_text(lines: list[str], span: CodeSpan) -> str:
    return "\n".join(lines[span.start_line - 1:span.end_line])


def find_block_end_by_indent(lines: list[str], start_index: int) -> int:
    if start_index >= len(lines):
        return start_index
    start_line = lines[start_index]
    base_indent = len(start_line) - len(start_line.lstrip())
    end = start_index
    for idx in range(start_index + 1, len(lines)):
        text = lines[idx]
        if not text.strip():
            end = idx
            continue
        indent = len(text) - len(text.lstrip())
        if indent <= base_indent:
            break
        end = idx
    return end


def stable_shape_hash(fields: tuple[ContractFieldFact, ...]) -> str | None:
    if not fields:
        return None
    payload: list[dict[str, Any]] = [
        {
            "path": f.field_path,
            "name": f.field_name,
            "type": f.field_type,
            "required": f.is_required,
        }
        for f in sorted(fields, key=lambda item: item.field_path)
    ]
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def strip_string_literals(source: str) -> str:
    return re.sub(r"(['\"])(?:\\.|(?!\1).)*\1", "''", source)


def safe_env_content(content: str) -> str:
    """Keep only env variable names; remove values to avoid secret exposure."""
    out: list[str] = []
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            out.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        out.append(f"{key}=")
    return "\n".join(out)
