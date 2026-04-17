# app/project_manager/factory.py
from __future__ import annotations

import logging

from LLM.client import LLMClient
from LLM.provider import LLMProvider
from indexing_engine import IndexEngine
from project_manager.config import (
    DEFAULT_PM_MODEL,
    ProjectManagerModelConfig,
)
from project_manager.context_management_agent import ContextManagementAgent
from project_manager.manager_agent import ManagerAgent
from project_manager.task_decomposition_agent import TaskDecompositionAgent
from project_manager.task_management_agent import TaskManagementAgent


logger = logging.getLogger(__name__)


def build_llm_client(
    provider: LLMProvider,
    *,
    default_model: str = DEFAULT_PM_MODEL,
) -> LLMClient:
    logger.info("Building LLMClient with default_model=%s", default_model)
    return LLMClient(
        provider=provider,
        default_model=default_model,
        strict_json=True,
        max_retries=1,
    )


def build_project_manager_agents(
    *,
    provider: LLMProvider,
    pm_config: ProjectManagerModelConfig,
    index_engine: IndexEngine,
) -> tuple[
    list[ManagerAgent],
    list[TaskDecompositionAgent],
    list[ContextManagementAgent],
    list[TaskManagementAgent],
]:
    logger.info("Creating project manager agent pools")
    manager_agents = [
        ManagerAgent(
            id=f"pm_manager_{i + 1}",
            name=f"PM Manager Agent {i + 1}",
            llm_client=build_llm_client(
                provider,
                default_model=pm_config.manager_agent.model,
            ),
            model_name=pm_config.manager_agent.model,
        )
        for i in range(pm_config.manager_agent.number)
    ]

    decomposition_agents = [
        TaskDecompositionAgent(
            id=f"pm_decomposition_{i + 1}",
            name=f"PM Task Decomposition Agent {i + 1}",
            llm_client=build_llm_client(
                provider,
                default_model=pm_config.task_decomposition_agent.model,
            ),
            model_name=pm_config.task_decomposition_agent.model,
        )
        for i in range(pm_config.task_decomposition_agent.number)
    ]

    context_agents = [
        ContextManagementAgent(
            id=f"pm_context_{i + 1}",
            name=f"PM Context Agent {i + 1}",
            llm_client=build_llm_client(
                provider,
                default_model=pm_config.context_management_agent.model,
            ),
            model_name=pm_config.context_management_agent.model,
            index_engine=index_engine,
        )
        for i in range(pm_config.context_management_agent.number)
    ]

    task_agents = [
        TaskManagementAgent(
            id=f"pm_task_{i + 1}",
            name=f"PM Task Management Agent {i + 1}",
            llm_client=build_llm_client(
                provider,
                default_model=pm_config.task_management_agent.model,
            ),
            model_name=pm_config.task_management_agent.model,
        )
        for i in range(pm_config.task_management_agent.number)
    ]

    for manager in manager_agents:
        manager.task_decomposition_agents.extend(decomposition_agents)
        manager.context_management_agents.extend(context_agents)
        manager.task_management_agents.extend(task_agents)

    logger.info(
        "Project manager pools created manager=%s decomposition=%s context=%s task=%s",
        len(manager_agents),
        len(decomposition_agents),
        len(context_agents),
        len(task_agents),
    )
    return (
        manager_agents,
        decomposition_agents,
        context_agents,
        task_agents,
    )
