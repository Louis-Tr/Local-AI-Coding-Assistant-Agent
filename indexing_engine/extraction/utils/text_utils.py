"""
Small text helpers.
"""

from __future__ import annotations


def safe_splitlines(text: str) -> list[str]:
    return text.splitlines()


def get_line_range_text(text: str, start_line: int, end_line: int) -> str:
    lines = safe_splitlines(text)
    start_idx = max(0, start_line - 1)
    end_idx = max(start_idx, end_line)
    return "\n".join(lines[start_idx:end_idx])
