from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Mapping

from LLM.factory import build_llm_client
from indexing_engine import EngineConfig, IndexEngine
from project_manager.factory import (
    ScopedProjectManagerController,
    build_scoped_project_manager,
)

logger = logging.getLogger(__name__)


class BuildController:
    """
    Build controller for the new scoped project-manager agents.

    Wires:
    - ManagerAgent
    - ContextManagementAgent
    - TaskDecompositionAgent
    - TaskManagementAgent placeholder
    - ExecutionAgent placeholders
    """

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
            config=config, project_manager_config=project_manager_config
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
        default_model = str(project_manager_config.get("default_model", "")).strip()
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
        strict_json = bool(project_manager_config.get("strict_json", True))
        max_retries = int(project_manager_config.get("max_retries", 1))

        return build_llm_client(
            provider_name=provider_name,
            api_key=api_key,
            default_model=default_model,
            strict_json=strict_json,
            max_retries=max_retries,
        )

    @staticmethod
    def _build_index_engine(config: Mapping[str, Any]) -> IndexEngine | None:
        index_engine_section = _as_mapping(config.get("index_engine"))
        if not index_engine_section:
            logger.info(
                "No index_engine section found; ContextManagementAgent will require one later."
            )
            return None

        repo_root = str(config.get("repo_root") or config.get("project_root") or "").strip()
        if not repo_root:
            raise ValueError(
                "Config field 'project_root' (or 'repo_root') is required when index_engine exists."
            )

        snapshot_dir = _resolve_path(
            repo_root, str(index_engine_section.get("snapshot_dir", "")).strip()
        )
        index_dir_value = str(
            index_engine_section.get("index_dir")
            or index_engine_section.get("index_store_dir")
            or ""
        ).strip()
        index_dir = _resolve_path(
            repo_root,
            index_dir_value,
        )
        if not snapshot_dir:
            raise ValueError("Config field 'index_engine.snapshot_dir' is required.")
        if not index_dir:
            raise ValueError("Config field 'index_engine.index_dir' is required.")

        engine_config = EngineConfig(
            repo_root=str(Path(repo_root).resolve()),
            snapshot_dir=snapshot_dir,
            index_dir=index_dir,
            supported_languages=list(
                index_engine_section.get("supported_languages", [])
            ),
            retrieval=dict(index_engine_section.get("retrieval", {})),
        )
        return IndexEngine(engine_config)


def _resolve_path(repo_root: str, value: str) -> str:
    if not value:
        return ""
    path = Path(value)
    if not path.is_absolute():
        path = Path(repo_root) / path
    return str(path.resolve())


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}
