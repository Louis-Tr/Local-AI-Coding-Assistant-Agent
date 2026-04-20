from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True, frozen=True)
class EngineConfig:
    repo_root: str
    snapshot_dir: str
    index_dir: str
    supported_languages: list[str] = field(
        default_factory=lambda: [
            "python",
            "javascript",
            "typescript",
            "json",
            "markdown",
            "yaml",
            "java",
            "sql",
        ]
    )
    retrieval: dict[str, Any] = field(default_factory=dict)

    @property
    def repo_root_path(self) -> Path:
        return Path(self.repo_root).resolve()

    @property
    def snapshot_dir_path(self) -> Path:
        return (self.repo_root_path / self.snapshot_dir).resolve()

    @property
    def index_dir_path(self) -> Path:
        return (self.repo_root_path / self.index_dir).resolve()
