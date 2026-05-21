from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


@dataclass(slots=True, frozen=True)
class IndexingConfig:
    repo_root: str
    index_store_dir: str


@dataclass(slots=True, frozen=True)
class AgentConfig:
    model: str = ""
    system_instruction: str = ""
    enabled: bool = True


@dataclass(slots=True, frozen=True)
class ProjectConfig:
    indexing_config: IndexingConfig
    snapshot_dir: str = ".snapshots"
    default_llm_provider: str = "openai"
    openai_api_key: str = ""
    context_agent: AgentConfig = field(default_factory=AgentConfig)
    decompose_agent: AgentConfig = field(default_factory=AgentConfig)
    task_agent: AgentConfig = field(default_factory=AgentConfig)
    manager_agent: AgentConfig = field(default_factory=AgentConfig)
    coding_agent: AgentConfig = field(default_factory=AgentConfig)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ProjectConfig":
        indexing = data.get("indexing_config") or {}
        return cls(
            indexing_config=IndexingConfig(
                repo_root=str(indexing.get("repo_root", "")),
                index_store_dir=str(indexing.get("index_store_dir", ".index")),
            ),
            snapshot_dir=str(data.get("snapshot_dir", ".snapshots")),
            openai_api_key=str(data.get("openai_api_key", "")),
            context_agent=_agent(data.get("context_agent")),
            decompose_agent=_agent(data.get("decompose_agent")),
            task_agent=_agent(data.get("task_agent")),
            manager_agent=_agent(data.get("manager_agent")),
            coding_agent=_agent(
                data.get("coding_agent")
                or data.get("execution_agent")
                or data.get("manager_agent")
            ),
            metadata=dict(data.get("metadata") or {}),
        )

    @classmethod
    def load_from_file(cls, path: str | Path) -> "ProjectConfig":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def _agent(value: Any) -> AgentConfig:
    if isinstance(value, AgentConfig):
        return value
    if not isinstance(value, Mapping):
        return AgentConfig()
    return AgentConfig(
        model=str(value.get("model", "")),
        system_instruction=str(value.get("system_instruction", "")),
        enabled=bool(value.get("enabled", True)),
    )


class ConfigController:
    def load_from_file(self, path: str | Path) -> ProjectConfig:
        return ProjectConfig.load_from_file(path)
