"""
Symbol normalization utilities.
"""

from __future__ import annotations

import re
from hashlib import sha1


class SymbolNormalizer:
    def normalize_name(self, name: str) -> str:
        normalized = name.strip()
        normalized = re.sub(r"\s+", " ", normalized)
        return normalized

    def build_symbol_id(
        self,
        file_path: str,
        name: str,
        kind: str,
        parent_symbol_id: str | None = None,
    ) -> str:
        base = (
            f"{file_path}|{kind}|{self.normalize_name(name)}|{parent_symbol_id or ''}"
        )
        return sha1(base.encode("utf-8")).hexdigest()
