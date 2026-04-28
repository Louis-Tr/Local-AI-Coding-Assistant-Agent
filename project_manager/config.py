from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context_management_agent import ContextManagementAgentConfig
from .manager_agent import ManagerAgentConfig
from .task_decomposition_agent import TaskDecompositionAgentConfig

DEFAULT_MODEL = "gpt-5.4-mini-2026-03-17"


@dataclass(slots=True, frozen=True)
class ScopedProjectManagerConfig:
    manager: ManagerAgentConfig
    context: ContextManagementAgentConfig
    decomposition: TaskDecompositionAgentConfig
    task_management: dict[str, Any]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ScopedProjectManagerConfig":
        pm = data.get("project_manager", {})  # ✅ ADD THIS

        default_model = str(pm.get("default_model") or DEFAULT_MODEL)

        manager = pm.get("manager") or {}
        context = pm.get("context_management_agent") or {}
        decomposition = pm.get("task_decomposition_agent") or {}
        task_management = pm.get("task_management_agent") or {}

        return cls(
            manager=ManagerAgentConfig(
                model=str(manager.get("model") or default_model),
                system_instruction=str(manager.get("system_instruction") or ""),
                max_decomposition_depth=int(
                    manager.get("max_decomposition_depth") or 8
                ),
                max_total_tasks=int(manager.get("max_total_tasks") or 64),
            ),
            context=ContextManagementAgentConfig(
                model=str(context.get("model") or default_model),
                system_instruction=str(context.get("system_instruction") or ""),
                confidence_threshold=float(context.get("confidence_threshold") or 0.8),
                max_retries=int(context.get("max_retries") or 2),
            ),
            decomposition=TaskDecompositionAgentConfig(
                model=str(decomposition.get("model") or default_model),
                system_instruction=str(decomposition.get("system_instruction") or ""),
            ),
            task_management=task_management,  # ✅ FIXED
        )
