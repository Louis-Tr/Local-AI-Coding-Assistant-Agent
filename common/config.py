from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class IndexingConfig:
    repo_root: Path
    index_store_dir: Path

    @property
    def db_path(self) -> Path:
        return self.index_store_dir / "index.sqlite"


@dataclass(frozen=True)
class ContextAgentConfig:
    model: str
    system_instruction: str


@dataclass(frozen=True)
class DecomposeAgentConfig:
    model: str
    system_instruction: str


@dataclass(frozen=True)
class TaskAgentConfig:
    model: str
    system_instruction: str


@dataclass(frozen=True)
class ManagerAgentConfig:
    model: str
    system_instruction: str


@dataclass(frozen=True)
class CodingAgentConfig:
    model: str
    system_instruction: str


@dataclass(frozen=True)
class ProjectConfig:
    indexing_config: IndexingConfig
    snapshot_dir: Path
    default_llm_provider: str
    openai_api_key: str
    context_agent: ContextAgentConfig
    decompose_agent: DecomposeAgentConfig
    task_agent: TaskAgentConfig
    manager_agent: ManagerAgentConfig
    coding_agent: CodingAgentConfig
