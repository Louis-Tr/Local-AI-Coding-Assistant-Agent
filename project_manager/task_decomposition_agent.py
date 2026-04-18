# app/project_manager/task_decomposition_agent.py
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from LLM.client import LLMClient
from LLM.data_class import LLMTask
from common import Agent, AgentStatus, DepartmentType

logger = logging.getLogger(__name__)


class TaskDecompositionAgentStatus(str, Enum):
    IDLE = "idle"
    ANALYZING_REQUEST = "analyzing_request"
    DECOMPOSING_TASK = "decomposing_task"
    ADJUSTING_SCOPE = "adjusting_scope"
    WAITING_FOR_INPUT = "waiting_for_input"
    BLOCKED = "blocked"


class TaskScopeSize(str, Enum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


@dataclass(slots=True)
class TaskDecompositionAgent(Agent):
    department_type: DepartmentType = DepartmentType.PROJECT_MANAGER
    status: AgentStatus = AgentStatus.IDLE
    role: str = "task_decomposition_agent"
    llm_client: LLMClient | None = None
    model_name: str | None = None

    decomposition_status: TaskDecompositionAgentStatus = (
        TaskDecompositionAgentStatus.IDLE
    )
    scope_size: TaskScopeSize = TaskScopeSize.MEDIUM

    active_user_request: Optional[str] = None
    active_project_id: Optional[str] = None
    active_workflow_id: Optional[str] = None

    produced_task_ids: list[str] = field(default_factory=list)
    dependency_task_ids: list[str] = field(default_factory=list)
    decomposition_notes: list[str] = field(default_factory=list)

    metadata: dict[str, Any] = field(default_factory=dict)

    def set_user_request(self, request: str) -> None:
        self.active_user_request = request
        self.decomposition_status = TaskDecompositionAgentStatus.ANALYZING_REQUEST
        self.status = AgentStatus.WORKING

    def start_decomposition(self) -> None:
        self.decomposition_status = TaskDecompositionAgentStatus.DECOMPOSING_TASK
        self.status = AgentStatus.WORKING

    def set_scope_size(self, scope_size: TaskScopeSize) -> None:
        self.scope_size = scope_size
        self.decomposition_status = TaskDecompositionAgentStatus.ADJUSTING_SCOPE

    def add_produced_task(self, task_id: str) -> None:
        if task_id not in self.produced_task_ids:
            self.produced_task_ids.append(task_id)

    def add_dependency_task(self, task_id: str) -> None:
        if task_id not in self.dependency_task_ids:
            self.dependency_task_ids.append(task_id)

    def add_note(self, note: str) -> None:
        self.decomposition_notes.append(note)

    def wait_for_input(self) -> None:
        self.decomposition_status = TaskDecompositionAgentStatus.WAITING_FOR_INPUT
        self.status = AgentStatus.WAITING

    def mark_blocked(self) -> None:
        self.decomposition_status = TaskDecompositionAgentStatus.BLOCKED
        self.status = AgentStatus.BLOCKED

    def reset(self) -> None:
        self.decomposition_status = TaskDecompositionAgentStatus.IDLE
        self.status = AgentStatus.IDLE
        self.assigned_task_id = None
        self.active_user_request = None

    def decompose(self, request: str, scope_size: str) -> dict[str, Any] | None:
        logger.info(
            "TaskDecompositionAgent(%s) decompose scope_size=%s request=%r",
            self.id,
            scope_size,
            request,
        )
        if self.llm_client is None:
            logger.warning("TaskDecompositionAgent(%s) missing llm_client", self.id)
            return None

        task = LLMTask(
            name="project_manager.task_decomposition",
            system_context=(
                "You are a task decomposition agent. "
                "Break the request into implementation-ready tasks."
            ),
            task_prompt=(
                f"Decompose this request into {scope_size} scope tasks:\n{request}"
            ),
            response_schema={
                "type": "object",
                "properties": {
                    "tasks": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "title": {"type": "string"},
                                "description": {"type": "string"},
                                "depends_on": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "required": ["id", "title", "description", "depends_on"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["tasks"],
                "additionalProperties": False,
            },
            model=self.model_name,
            metadata={"expect_json": True},
        )
        result = self.llm_client.run_task(task)
        logger.info("TaskDecompositionAgent(%s) decomposition finished", self.id)
        return result.parsed_json
