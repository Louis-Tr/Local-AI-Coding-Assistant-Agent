from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .config import ProjectConfig
from .contracts import ExecutionReadyTask, TaskManagementResult


@dataclass(slots=True)
class TaskManagementAgent:
    """
    Owns final atomic task acceptance/scheduling boundary.

    It does not retrieve context, decompose, or generate code.
    """

    config: Any

    @classmethod
    def build(cls, *, project_config: ProjectConfig) -> "TaskManagementAgent":
        return cls(config=project_config.task_agent)

    def accept_atomic_tasks(
        self,
        *,
        workflow_id: str,
        tasks: Sequence[ExecutionReadyTask | Mapping[str, Any]],
    ) -> TaskManagementResult:
        task_ids: list[str] = []
        for task in tasks:
            task_ids.append(task.task_id if isinstance(task, ExecutionReadyTask) else str(task.get("task_id", "")))
        return TaskManagementResult(
            workflow_id=workflow_id,
            status="accepted",
            accepted_task_count=len(task_ids),
            task_ids=task_ids,
            notes=["Atomic tasks accepted by TaskManagementAgent."],
        )

    # Backward-compatible alias for older callers.
    def accept_unit_tasks(
        self,
        *,
        workflow_id: str,
        tasks: Sequence[ExecutionReadyTask | Mapping[str, Any]],
    ) -> TaskManagementResult:
        return self.accept_atomic_tasks(workflow_id=workflow_id, tasks=tasks)

    def assign_tasks(
        self,
        *,
        tasks: Sequence[ExecutionReadyTask | Mapping[str, Any]],
        workflow_id: str | None = None,
    ) -> TaskManagementResult:
        return self.accept_atomic_tasks(workflow_id=workflow_id or "workflow_unknown", tasks=tasks)
