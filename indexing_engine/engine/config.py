from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True, frozen=True)
class RetrievalConfigData:
    top_k: int = 10


@dataclass(slots=True, frozen=True)
class EngineConfig:
    repo_root: str
    snapshot_dir: str = ".super_agent/snapshots"
    index_dir: str = ".super_agent/indexes"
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
    def __init__(self, file_name: str = ".super_agent.config") -> None:
        self._file_name = file_name

    def load(self, start_path: str | Path = ".") -> EngineConfig:
        start = Path(start_path).resolve()
        config_path = self._find_config(start)

        with config_path.open("r", encoding="utf-8") as file_obj:
            payload = json.load(file_obj)

        retrieval_payload = payload.get("retrieval", {})

        return EngineConfig(
            repo_root=payload["repo_root"],
            snapshot_dir=payload.get("snapshot_dir", ".super_agent/snapshots"),
            index_dir=payload.get("index_dir", ".super_agent/indexes"),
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

    def _find_config(self, start: Path) -> Path:
        current = start
        for candidate in [current, *current.parents]:
            path = candidate / self._file_name
            if path.exists():
                return path
        raise FileNotFoundError(f"Could not find {self._file_name} from {start}")