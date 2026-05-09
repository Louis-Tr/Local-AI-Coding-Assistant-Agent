from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Mapping
from uuid import uuid4

from .atomic_dependency_planner import AtomicDependencyPlanner
from .coding_agent import CodingAgent
from .config import ProjectConfig
from .context_management_agent import ContextManagementAgent
from .contracts import (
    AppLayer,
    BlockedTask,
    CodingTaskResult,
    ContextPackage,
    ExecutionReadyTask,
    FinalWorkflowResult,
    NEXT_LOWER_TASK_LEVEL,
    Operation,
    RequestAnalysisResult,
    RequestRecord,
    RouteDecision,
    TargetRef,
    TargetType,
    TaskLevel,
    TaskNode,
    TaskReadinessReview,
    TaskStatus, AtomicDependencyPlan,
)
from .llm_utils import build_default_llm_client, run_llm_json
from .task_decomposition_agent import TaskDecompositionAgent
from .task_management_agent import TaskManagementAgent


_BROAD_ATOMIC_PHRASES = (
    "implement feature",
    "build feature",
    "fix system",
    "add full support",
    "refactor app",
    "make it work",
    "handle everything",
    "end to end",
    "full stack",
)


@dataclass(slots=True)
class ManagerAgent:
    """
    Orchestrates the deterministic web/app manager workflow.

    Boundary:
    - Manager owns workflow order only.
    - LLM proposes request analysis/decomposition.
    - Deterministic router decides flow.
    - CodingAgent only receives atomic_change tasks.
    """

    llm_client: Any
    config: Any
    context_agent: ContextManagementAgent
    decomposition_agent: TaskDecompositionAgent
    task_management_agent: TaskManagementAgent
    atomic_dependency_planner: AtomicDependencyPlanner
    coding_agent: CodingAgent
    max_decomposition_depth: int = 3
    max_total_tasks: int = 50
    max_atomic_tasks: int = 25

    @classmethod
    def build(
        cls,
        *,
        project_config: ProjectConfig,
        context_agent: ContextManagementAgent,
        decomposition_agent: TaskDecompositionAgent,
        task_management_agent: TaskManagementAgent,
        atomic_dependency_planner: AtomicDependencyPlanner,
        coding_agent: CodingAgent,
        llm_client: Any | None = None,
    ) -> "ManagerAgent":
        if llm_client is None:
            llm_client = build_default_llm_client(
                api_key=project_config.openai_api_key,
                default_model=project_config.manager_agent.model,
            )
        return cls(
            llm_client=llm_client,
            config=project_config.manager_agent,
            context_agent=context_agent,
            decomposition_agent=decomposition_agent,
            task_management_agent=task_management_agent,
            coding_agent=coding_agent,
            atomic_dependency_planner=atomic_dependency_planner,
        )

    def _analyze_request(
            self,
            *,
            request_record: RequestRecord,
            global_context: ContextPackage,
    ) -> RequestAnalysisResult:
        """
        Analyze the request and return a RequestAnalysisResult.
        :param request_record:
        :param global_context:
        :return:
        """


def _replace_task(tasks: list[TaskNode], updated: TaskNode) -> list[TaskNode]:
    return [updated if task.task_id == updated.task_id else task for task in tasks]
