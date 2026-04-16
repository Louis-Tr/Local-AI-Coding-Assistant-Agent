"""
Small tokenization helpers for deterministic local indexing.
"""

from __future__ import annotations

import re


_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_./:-]*")


def tokenize(text: str) -> list[str]:
    return [match.group(0).casefold() for match in _TOKEN_RE.finditer(text or "")]
