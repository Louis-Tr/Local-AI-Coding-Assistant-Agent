from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Mapping

from LLM.factory import build_llm_client
from .config_controller import ConfigController
from indexing.orchestration.build_coordinator import IndexBuildCoordinator
from indexing.storage import IndexRepository
from project_manager.factory import (
    ScopedProjectManagerController,
    build_scoped_project_manager,
)

logger = logging.getLogger(__name__)


class NewIndexContextAdapter:
    def __init__(self, *, repository: IndexRepository, repo_root: Path) -> None:
        self.repository = repository
        self.repo_root = repo_root

    def get_project_structure(self) -> dict[str, Any]:
        snapshot = self.repository.read_snapshot()
        paths = sorted(snapshot.nodes_by_path.keys())
        return {"repo_root": str(self.repo_root), "paths": paths}

    def retrieve(self, query: str, scope: str = "auto", **_: Any) -> dict[str, Any]:
        snapshot = self.repository.read_snapshot()
        q = query.lower()

        matches: list[dict[str, Any]] = []
        for path, node in snapshot.nodes_by_path.items():
            text = path.lower()
            if q in text or any(token in text for token in q.split()):
                matches.append(
                    {
                        "type": "file",
                        "path": path,
                        "score": 1,
                        "summary": str(node),
                    }
                )

        return {
            "query": query,
            "scope": str(scope),
            "matches": matches[:20],
        }

    def ask_context(
        self, query: str, scope: str = "auto", **kwargs: Any
    ) -> dict[str, Any]:
        return self.retrieve(query=query, scope=scope, **kwargs)

    def get_context_for_query(
        self, query: str, scope: str = "auto", **kwargs: Any
    ) -> dict[str, Any]:
        return self.retrieve(query=query, scope=scope, **kwargs)

    def assemble_context(
        self, query: str, scope: str = "auto", **kwargs: Any
    ) -> dict[str, Any]:
        return self.retrieve(query=query, scope=scope, **kwargs)


class BuildController:
    @classmethod
    def build_pipeline_from_file(
        cls,
        *,
        config_path: str | Path,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        prepared_config = ConfigController().load_from_file(config_path)
        return cls.build_pipeline(config=prepared_config, metadata=metadata)

    @classmethod
    def build_pipeline(
        cls,
        *,
        config: Mapping[str, Any],
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        prepared_config = ConfigController().prepare_config(config)
        controller = cls.build_project_manager_controller(
            config=prepared_config,
            metadata=metadata,
        )
        return {
            "config": prepared_config,
            "project_manager_controller": controller,
            "manager_agent": controller.manager_agent,
            "context_agent": controller.context_agent,
            "task_decomposition_agent": controller.task_decomposition_agent,
            "task_management_agent": controller.task_management_agent,
            "execution_agents": controller.execution_agents,
            "index_engine": controller.context_agent.index_engine,
        }

    @classmethod
    def build_project_manager_controller(
        cls,
        *,
        config: Mapping[str, Any],
        metadata: Mapping[str, Any] | None = None,
    ) -> ScopedProjectManagerController:
        project_manager_config = _as_mapping(config.get("project_manager"))
        if not project_manager_config:
            raise ValueError("Config is missing required 'project_manager' section.")

        llm_client = cls._build_llm_client(
            config=config,
            project_manager_config=project_manager_config,
        )
        index_engine = cls._build_index_engine(config)

        return build_scoped_project_manager(
            config=project_manager_config,
            llm_client=llm_client,
            index_engine=index_engine,
            metadata=metadata,
        )

    @staticmethod
    def _build_llm_client(
        *, config: Mapping[str, Any], project_manager_config: Mapping[str, Any]
    ) -> Any:
        default_model = str(
            project_manager_config.get("default_model")
            or project_manager_config.get("model")
            or ""
        ).strip()
        if not default_model:
            raise ValueError(
                "Config field 'project_manager.default_model' is required."
            )

        provider_name = str(
            config.get("provider_name")
            or project_manager_config.get("provider_name")
            or "openai"
        ).strip()

        api_key = (
            str(
                config.get("openai_api_key")
                or project_manager_config.get("openai_api_key")
                or ""
            ).strip()
            or None
        )

        return build_llm_client(
            provider_name=provider_name,
            api_key=api_key,
            default_model=default_model,
            strict_json=bool(project_manager_config.get("strict_json", True)),
            max_retries=int(project_manager_config.get("max_retries", 1)),
        )

    @staticmethod
    def _build_index_engine(config: Mapping[str, Any]) -> NewIndexContextAdapter | None:
        index_section = _as_mapping(config.get("index_engine"))
        if not index_section:
            return None

        repo_root_raw = str(
            config.get("repo_root") or config.get("project_root") or ""
        ).strip()
        if not repo_root_raw:
            raise ValueError("Config requires 'repo_root' or 'project_root'.")

        repo_root = Path(repo_root_raw).resolve()

        index_dir_raw = str(
            index_section.get("index_dir")
            or index_section.get("index_store_dir")
            or ".super_agent/indexes"
        ).strip()

        index_dir = Path(index_dir_raw)
        if not index_dir.is_absolute():
            index_dir = repo_root / index_dir
        index_dir.mkdir(parents=True, exist_ok=True)

        db_path = index_dir / "index.sqlite3"

        repository = IndexRepository(db_path)
        coordinator = IndexBuildCoordinator(repository)

        build_mode = str(index_section.get("build_mode") or "incremental").lower()
        if build_mode == "full":
            coordinator.build_full(repo_root)
        else:
            coordinator.build_incremental(repo_root)

        return NewIndexContextAdapter(repository=repository, repo_root=repo_root)


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}
