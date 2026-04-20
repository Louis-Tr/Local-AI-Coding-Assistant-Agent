from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

from LLM.client import LLMClient
from LLM.factory import build_llm_client
from indexing_engine import IndexEngine, EngineConfig
from project_manager.context_management_agent import ContextManagementAgent
from project_manager.manager_agent import ManagerAgent
from project_manager.task_decomposition_agent import TaskDecompositionAgent
from project_manager.task_management_agent import TaskManagementAgent

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ProjectManagerController:
    manager_agent: ManagerAgent
    context_management_agents: list[ContextManagementAgent] = field(
        default_factory=list
    )
    task_decomposition_agents: list[TaskDecompositionAgent] = field(
        default_factory=list
    )
    task_management_agents: list[TaskManagementAgent] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class BuildController:
    """
    Builds the project-manager controller and all subordinate agents from a config dict.

    Notes:
    - This builder does not load config files. It accepts an already-loaded dict.
    - Empty `model` fields inherit from the section `default_model`.
    - This builder creates one LLM client per built agent using the resolved model.
    - Agent builders remain the source of truth for validating their own config shapes.
    """

    @classmethod
    def build_project_manager_controller(
        cls,
        *,
        config: Mapping[str, Any],
        manager_agent_id: Optional[str] = None,
        context_agent_ids: Optional[list[str]] = None,
        decomposition_agent_ids: Optional[list[str]] = None,
        task_management_agent_ids: Optional[list[str]] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> ProjectManagerController:
        logger.info("BuildController building project_manager controller")
        index_engine = cls._build_index_engine(config)

        project_manager_config = _as_mapping(config.get("project_manager"))
        if not project_manager_config:
            raise ValueError("Config is missing required 'project_manager' section.")

        default_model = str(project_manager_config.get("default_model", "")).strip()
        if not default_model:
            raise ValueError("'project_manager.default_model' is required.")
        project_manager_snapshot_dir = str(
            project_manager_config.get("snapshot_dir", "")
        ).strip()
        if not project_manager_snapshot_dir:
            raise ValueError("'project_manager.snapshot_dir' is required.")

        logger.debug(
            "BuildController resolved project_manager default_model=%s", default_model
        )

        manager_config = cls._resolve_agent_model(
            _as_mapping(project_manager_config.get("manager")),
            default_model,
            root_config=config,
        )
        manager_config["snapshot_dir"] = project_manager_snapshot_dir
        context_config = cls._resolve_agent_model(
            _as_mapping(project_manager_config.get("context_management_agent")),
            default_model,
            root_config=config,
        )
        decomposition_config = cls._resolve_agent_model(
            _as_mapping(
                project_manager_config.get("task_decomposition_agent")
                or project_manager_config.get("task_decompose_agent")
            ),
            default_model,
            root_config=config,
        )
        task_management_config = cls._resolve_agent_model(
            _as_mapping(project_manager_config.get("task_management_agent")),
            default_model,
            root_config=config,
        )

        manager_agent = ManagerAgent.build_from_config(
            config=manager_config,
            llm_client=cls._build_llm_client(manager_config),
            agent_id=manager_agent_id,
        )

        context_agents = cls._build_context_agents(
            config=context_config,
            agent_ids=context_agent_ids,
            index_engine=index_engine,
        )
        decomposition_agents = cls._build_decomposition_agents(
            config=decomposition_config,
            agent_ids=decomposition_agent_ids,
        )
        task_management_agents = cls._build_task_management_agents(
            config=task_management_config,
            agent_ids=task_management_agent_ids,
        )

        manager_agent.context_management_agents = context_agents
        manager_agent.task_decomposition_agents = decomposition_agents
        manager_agent.task_management_agents = task_management_agents

        logger.info(
            "BuildController built manager controller context_agents=%s decomposition_agents=%s task_management_agents=%s",
            len(context_agents),
            len(decomposition_agents),
            len(task_management_agents),
        )

        return ProjectManagerController(
            manager_agent=manager_agent,
            context_management_agents=context_agents,
            task_decomposition_agents=decomposition_agents,
            task_management_agents=task_management_agents,
            metadata=metadata or {},
        )

    @staticmethod
    def _resolve_agent_model(
        agent_config: Mapping[str, Any],
        default_model: str,
        *,
        root_config: Mapping[str, Any],
    ) -> dict[str, Any]:
        if not agent_config:
            raise ValueError("Agent config section is missing or empty.")

        logger.debug("BuildController resolving agent model")
        resolved = dict(agent_config)
        model = str(resolved.get("model", "")).strip()
        resolved["model"] = model or default_model

        openai_api_key = str(root_config.get("openai_api_key", "")).strip()
        if openai_api_key and "openai_api_key" not in resolved:
            resolved["openai_api_key"] = openai_api_key

        return resolved

    @staticmethod
    def _build_index_engine(config: Mapping[str, Any]) -> IndexEngine | None:
        index_engine_section = _as_mapping(config.get("index_engine"))
        if not index_engine_section:
            return None

        repo_root = str(config.get("repo_root", "")).strip()
        if not repo_root:
            raise ValueError("Config is missing required top-level 'repo_root'.")

        snapshot_dir = str(index_engine_section.get("snapshot_dir", "")).strip()
        index_dir = str(index_engine_section.get("index_dir", "")).strip()

        if not snapshot_dir:
            raise ValueError("Config field 'index_engine.snapshot_dir' is required.")
        if not index_dir:
            raise ValueError("Config field 'index_engine.index_dir' is required.")

        engine_config = EngineConfig(
            repo_root=repo_root,
            snapshot_dir=snapshot_dir,
            index_dir=index_dir,
            supported_languages=list(
                index_engine_section.get("supported_languages", [])
            ),
            retrieval=dict(index_engine_section.get("retrieval", {})),
        )
        return IndexEngine(engine_config)

    @classmethod
    def _build_context_agents(
        cls,
        *,
        config: Mapping[str, Any],
        agent_ids: Optional[list[str]],
        index_engine: IndexEngine | None,
    ) -> list[ContextManagementAgent]:
        agent_ids = agent_ids or [None]
        agents: list[ContextManagementAgent] = []

        for agent_id in agent_ids:
            agents.append(
                ContextManagementAgent.build_from_config(
                    config=config,
                    llm_client=cls._build_llm_client(config),
                    agent_id=agent_id,
                    index_engine=index_engine,
                )
            )
        return agents

    @classmethod
    def _build_decomposition_agents(
        cls,
        *,
        config: Mapping[str, Any],
        agent_ids: Optional[list[str]],
    ) -> list[TaskDecompositionAgent]:
        agent_ids = agent_ids or [None]
        agents: list[TaskDecompositionAgent] = []
        logger.debug(
            "BuildController building %s task_decomposition_agent(s)", len(agent_ids)
        )
        for agent_id in agent_ids:
            agents.append(
                TaskDecompositionAgent.build_from_config(
                    config=config,
                    llm_client=cls._build_llm_client(config),
                    agent_id=agent_id,
                )
            )
        return agents

    @classmethod
    def _build_task_management_agents(
        cls,
        *,
        config: Mapping[str, Any],
        agent_ids: Optional[list[str]],
    ) -> list[TaskManagementAgent]:
        agent_ids = agent_ids or [None]
        agents: list[TaskManagementAgent] = []
        logger.debug(
            "BuildController building %s task_management_agent(s)", len(agent_ids)
        )
        for agent_id in agent_ids:
            agents.append(
                TaskManagementAgent.build_from_config(
                    config=config,
                    llm_client=cls._build_llm_client(config),
                    agent_id=agent_id,
                )
            )
        return agents

    @staticmethod
    def _build_llm_client(agent_config: Mapping[str, Any]) -> LLMClient:
        model = str(agent_config.get("model", "")).strip()
        if not model:
            raise ValueError("Cannot build LLM client without a resolved model.")

        provider_name = (
            str(agent_config.get("provider_name", "openai")).strip() or "openai"
        )
        api_key = str(agent_config.get("openai_api_key", "")).strip() or None
        strict_json = bool(agent_config.get("strict_json", True))
        max_retries = int(agent_config.get("max_retries", 1))

        return build_llm_client(
            provider_name=provider_name,
            api_key=api_key,
            default_model=model,
            strict_json=strict_json,
            max_retries=max_retries,
        )


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}
