from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context_management_agent import ContextManagementAgentConfig
from .execution_agents import ExecutionAgentConfig
from .manager_agent import ManagerAgentConfig
from .task_decomposition_agent import TaskDecompositionAgentConfig

DEFAULT_MODEL = "gpt-5.4-mini-2026-03-17"


@dataclass(slots=True, frozen=True)
class ScopedProjectManagerConfig:
    manager: ManagerAgentConfig
    context: ContextManagementAgentConfig
    decomposition: TaskDecompositionAgentConfig
    task_management: dict[str, Any]
    execution_agents: dict[str, ExecutionAgentConfig]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ScopedProjectManagerConfig":
        pm = (
            data.get("project_manager")
            if isinstance(data.get("project_manager"), Mapping)
            else data
        )
        pm = pm if isinstance(pm, Mapping) else {}
        default_model = str(pm.get("default_model") or pm.get("model") or DEFAULT_MODEL)
        global_instruction = str(pm.get("system_instruction") or "")

        manager = pm.get("manager") or {}
        context = pm.get("context_management_agent") or {}
        decomposition = pm.get("task_decomposition_agent") or {}
        task_management = pm.get("task_management_agent") or {}
        execution_agents = pm.get("execution_agents") or {}

        execution_default_model = str(
            execution_agents.get("default_model") or default_model
        )

        def execution_agent_config(key: str) -> ExecutionAgentConfig:
            raw = execution_agents.get(key) or {}
            return ExecutionAgentConfig(
                model=str(raw.get("model") or execution_default_model),
                system_instruction=str(
                    raw.get("system_instruction") or global_instruction
                ),
                enabled=bool(raw.get("enabled", True)),
            )

        return cls(
            manager=ManagerAgentConfig(
                model=str(manager.get("model") or default_model),
                system_instruction=str(
                    manager.get("system_instruction") or global_instruction
                ),
                max_decomposition_depth=int(
                    manager.get("max_decomposition_depth") or 8
                ),
                max_total_tasks=int(manager.get("max_total_tasks") or 64),
            ),
            context=ContextManagementAgentConfig(
                model=str(context.get("model") or default_model),
                system_instruction=str(
                    context.get("system_instruction") or global_instruction
                ),
                confidence_threshold=float(context.get("confidence_threshold") or 0.8),
                max_retries=int(context.get("max_retries") or 2),
            ),
            decomposition=TaskDecompositionAgentConfig(
                model=str(decomposition.get("model") or default_model),
                system_instruction=str(
                    decomposition.get("system_instruction") or global_instruction
                ),
            ),
            task_management=task_management,
            execution_agents={
                "coding_execution_agent": execution_agent_config("coding_execution_agent"),
                "database_instruction_agent": execution_agent_config("database_instruction_agent"),
                "architecture_instruction_agent": execution_agent_config(
                    "architecture_instruction_agent"
                ),
                "testing_execution_agent": execution_agent_config("testing_execution_agent"),
            },
        )
