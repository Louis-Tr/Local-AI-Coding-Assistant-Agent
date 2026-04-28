from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from .contracts import ExecutionReadyTask


@dataclass(slots=True, frozen=True)
class TaskManagementAgentConfig:
    model: str = ""
    system_instruction: str = ""


@dataclass(slots=True)
class TaskManagementAgent:
    """
    Placeholder boundary.

    Owns task graph acceptance / future scheduling only.
    It does not execute code, retrieve context, or decompose tasks.
    """

    config: TaskManagementAgentConfig = field(default_factory=TaskManagementAgentConfig)

    def accept_unit_tasks(
        self,
        *,
        workflow_id: str,
        tasks: Sequence[ExecutionReadyTask | Mapping[str, Any]],
    ) -> dict[str, Any]:
        normalized = [
            task.to_payload() if isinstance(task, ExecutionReadyTask) else dict(task)
            for task in tasks
        ]
        return {
            "workflow_id": workflow_id,
            "status": "accepted",
            "task_count": len(normalized),
            "tasks": normalized,
            "source": "task_management_agent_placeholder",
        }

    # Compatibility name for older manager/build code.
    def assign_tasks(
        self,
        *,
        tasks: Sequence[ExecutionReadyTask | Mapping[str, Any]],
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        return self.accept_unit_tasks(
            workflow_id=workflow_id or "workflow_unknown",
            tasks=tasks,
        )
