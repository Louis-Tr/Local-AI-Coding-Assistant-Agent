# app/project_manager/task_management_agent.py
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Mapping

from LLM.client import LLMClient
from common import Agent, AgentStatus, DepartmentType

logger = logging.getLogger(__name__)


class TaskManagementAgentStatus(str, Enum):
    IDLE = "idle"
    ANALYZING_TASK = "analyzing_task"
    CHECKING_AGENT_AVAILABILITY = "checking_agent_availability"
    ASSIGNING_TASK = "assigning_task"
    MONITORING_TASK = "monitoring_task"
    WAITING_FOR_RESPONSE = "waiting_for_response"
    BLOCKED = "blocked"


@dataclass(slots=True, frozen=True)
class TaskManagementAgentConfig:
    model: str
    system_instruction: str
    assignment_response_schema: dict[str, Any]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TaskManagementAgentConfig":
        return cls(
            model=str(data.get("model", "")).strip(),
            system_instruction=str(data.get("system_instruction", "")).strip(),
            assignment_response_schema=dict(data.get("assignment_response_schema", {})),
        )


@dataclass(slots=True)
class TaskManagementAgent(Agent):
    department_type: DepartmentType = DepartmentType.PROJECT_MANAGER
    status: AgentStatus = AgentStatus.IDLE
    role: str = "task_management_agent"
    llm_client: LLMClient | None = None
    model_name: str | None = None
    agent_instruction: str = ""
    assignment_response_schema: dict[str, Any] = field(default_factory=dict)

    task_management_status: TaskManagementAgentStatus = TaskManagementAgentStatus.IDLE

    active_project_id: Optional[str] = None
    active_workflow_id: Optional[str] = None
    active_task_id: Optional[str] = None
    target_department: Optional[DepartmentType] = None

    managed_task_ids: list[str] = field(default_factory=list)
    assigned_task_ids: list[str] = field(default_factory=list)
    checked_agent_ids: list[str] = field(default_factory=list)
    task_notes: list[str] = field(default_factory=list)

    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def build_from_config(
        cls,
        *,
        config: Mapping[str, Any],
        llm_client: LLMClient | None,
        agent_id: str | None = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> "TaskManagementAgent":
        parsed_config = TaskManagementAgentConfig.from_dict(config)

        return cls(
            id=agent_id,
            name="task_management_agent",
            llm_client=llm_client,
            model_name=parsed_config.model,
            agent_instruction=parsed_config.system_instruction,
            assignment_response_schema=parsed_config.assignment_response_schema,
            metadata=metadata or {},
        )

    def set_active_task(
        self,
        task_id: str,
        target_department: Optional[DepartmentType] = None,
    ) -> None:
        self.active_task_id = task_id
        self.assigned_task_id = task_id
        self.target_department = target_department
        self.task_management_status = TaskManagementAgentStatus.ANALYZING_TASK
        self.status = AgentStatus.WORKING

    def start_availability_check(self) -> None:
        self.task_management_status = (
            TaskManagementAgentStatus.CHECKING_AGENT_AVAILABILITY
        )
        self.status = AgentStatus.WORKING

    def mark_agent_checked(self, agent_id: str) -> None:
        if agent_id not in self.checked_agent_ids:
            self.checked_agent_ids.append(agent_id)

    def start_assignment(self) -> None:
        self.task_management_status = TaskManagementAgentStatus.ASSIGNING_TASK
        self.status = AgentStatus.WORKING

    def mark_task_assigned(self, task_id: str) -> None:
        if task_id not in self.assigned_task_ids:
            self.assigned_task_ids.append(task_id)

    def start_monitoring(self) -> None:
        self.task_management_status = TaskManagementAgentStatus.MONITORING_TASK
        self.status = AgentStatus.WORKING

    def add_managed_task(self, task_id: str) -> None:
        if task_id not in self.managed_task_ids:
            self.managed_task_ids.append(task_id)

    def add_note(self, note: str) -> None:
        self.task_notes.append(note)

    def wait_for_response(self) -> None:
        self.task_management_status = TaskManagementAgentStatus.WAITING_FOR_RESPONSE
        self.status = AgentStatus.WAITING

    def mark_blocked(self) -> None:
        self.task_management_status = TaskManagementAgentStatus.BLOCKED
        self.status = AgentStatus.BLOCKED

    def reset(self) -> None:
        self.task_management_status = TaskManagementAgentStatus.IDLE
        self.status = AgentStatus.IDLE
        self.assigned_task_id = None
        self.active_task_id = None
        self.target_department = None

    def assign_task(
        self,
        *,
        task_id: str,
        target_department: str | None,
    ) -> dict[str, Any]:
        logger.info(
            "TaskManagementAgent(%s) assign_task task_id=%s target_department=%s",
            self.id,
            task_id,
            target_department,
        )

        self.set_active_task(task_id, target_department)
        self.start_availability_check()
        self.start_assignment()

        placeholder_result = {
            "task_id": task_id,
            "assigned_execution_agent": "none",
            "assignment_status": "queued",
            "source": "task_management_agent",
            "note": "Execution agent layer is not implemented yet.",
            "next_action": "await_execution_agent_implementation",
        }

        self.mark_task_assigned(task_id)
        self.start_monitoring()

        logger.info(
            "TaskManagementAgent(%s) placeholder assignment complete task_id=%s",
            self.id,
            task_id,
        )
        return placeholder_result
