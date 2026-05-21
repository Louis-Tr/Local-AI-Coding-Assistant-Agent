from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from common.config import (
    ContextAgentConfig,
    DecomposeAgentConfig,
    IndexingConfig,
    ManagerAgentConfig,
    ProjectConfig,
    TaskAgentConfig,
    CodingAgentConfig,
)


class ConfigController:
    def load_from_file(self, path: str | Path) -> ProjectConfig:
        config_path = Path(path)

        if not config_path.exists():
            raise FileNotFoundError(f"Config file does not exist: {config_path}")

        with config_path.open("r", encoding="utf-8") as f:
            raw = json.load(f)

        return self.load(raw)

    def load(self, raw: dict[str, Any]) -> ProjectConfig:
        indexing = raw.get("indexing_config")
        if not isinstance(indexing, dict):
            raise ValueError("Missing required object: indexing_config")

        return ProjectConfig(
            indexing_config=IndexingConfig(
                repo_root=Path(self._required(indexing, "repo_root")),
                index_store_dir=Path(self._required(indexing, "index_store_dir")),
            ),
            snapshot_dir=Path(self._required(raw, "snapshot_dir")),
            default_llm_provider=str(raw.get("default_llm_provider") or "openai"),
            openai_api_key=str(raw.get("openai_api_key") or ""),
            context_agent=self._agent(raw, "context_agent", ContextAgentConfig),
            decompose_agent=self._agent(raw, "decompose_agent", DecomposeAgentConfig),
            task_agent=self._agent(raw, "task_agent", TaskAgentConfig),
            manager_agent=self._agent(raw, "manager_agent", ManagerAgentConfig),
            coding_agent=self._agent(raw, "coding_agent", CodingAgentConfig),
        )

    def _agent(self, raw: dict[str, Any], key: str, cls: type) -> Any:
        value = raw.get(key)
        if not isinstance(value, dict):
            raise ValueError(f"Missing required object: {key}")

        return cls(
            model=str(self._required(value, "model")),
            system_instruction=str(self._required(value, "system_instruction")),
        )

    def _required(self, raw: dict[str, Any], key: str) -> Any:
        value = raw.get(key)
        if value is None or value == "":
            raise ValueError(f"Missing required config field: {key}")
        return value
