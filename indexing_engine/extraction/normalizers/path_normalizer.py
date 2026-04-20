"""
Path normalization utilities.
"""

from __future__ import annotations

from pathlib import Path


class PathNormalizer:
    def normalize(self, path: str | Path) -> str:
        return Path(path).as_posix()
