"""
Base parser utilities.
"""

from __future__ import annotations

from pathlib import Path


class BaseParser:
    parser_kind = "base"

    def _read_source(self, path: str) -> str:
        return Path(path).read_text(encoding="utf-8", errors="replace")
