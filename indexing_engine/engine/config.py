from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True, frozen=True)
class RetrievalConfigData:
    top_k: int = 10


@dataclass(slots=True, frozen=True)
class EngineConfig:
    repo_root: str
    snapshot_dir: str
    index_dir: str
    supported_languages: list[str] = field(default_factory=lambda: [
        "python",
        "javascript",
        "typescript",
        "json",
        "markdown",
        "yaml",
        "java",
        "sql",
    ])
    retrieval: RetrievalConfigData = field(default_factory=RetrievalConfigData)

    @property
    def repo_root_path(self) -> Path:
        return Path(self.repo_root).resolve()

    @property
    def snapshot_dir_path(self) -> Path:
        return (self.repo_root_path / self.snapshot_dir).resolve()

    @property
    def index_dir_path(self) -> Path:
        return (self.repo_root_path / self.index_dir).resolve()


class EngineConfigLoader:
    def load(self, payload: dict[str, Any]) -> EngineConfig:
        retrieval_payload = payload.get("retrieval", {})

        repo_root = payload.get("repo_root")
        snapshot_dir = payload.get("snapshot_dir")
        index_dir = payload.get("index_dir")

        if not repo_root:
            raise ValueError("index_engine.repo_root is required")
        if not snapshot_dir:
            raise ValueError("index_engine.snapshot_dir is required")
        if not index_dir:
            raise ValueError("index_engine.index_dir is required")

        return EngineConfig(
            repo_root=repo_root,
            snapshot_dir=snapshot_dir,
            index_dir=index_dir,
            supported_languages=payload.get("supported_languages", [
                "python",
                "javascript",
                "typescript",
                "json",
                "markdown",
                "yaml",
                "java",
                "sql",
            ]),
            retrieval=RetrievalConfigData(
                top_k=retrieval_payload.get("top_k", 10),
            ),
        )