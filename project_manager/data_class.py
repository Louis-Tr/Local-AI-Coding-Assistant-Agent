from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class ProjectManagerStatus(str, Enum):
    IDLE = "idle"
    ACTIVE = "active"
    BLOCKED = "blocked"
    COMPLETED = "completed"


class ProjectManagerAgentRole(str, Enum):
    MANAGER = "manager"
    TASK_DECOMPOSITION = "task_decomposition"
    CONTEXT_MANAGEMENT = "context_management"
    TASK_MANAGEMENT = "task_management"
    CODING = "coding"


@dataclass(slots=True)
class ProjectManager:
    status: ProjectManagerStatus = ProjectManagerStatus.IDLE
    active_project_id: Optional[str] = None
    active_user_request: Optional[str] = None
    active_workflow_id: Optional[str] = None
    manager_agent_id: Optional[str] = None
    task_decomposition_agent_id: Optional[str] = None
    context_management_agent_id: Optional[str] = None
    task_management_agent_id: Optional[str] = None
    coding_agent_id: Optional[str] = None
    owned_task_ids: list[str] = field(default_factory=list)
    owned_context_ids: list[str] = field(default_factory=list)
    owned_workflow_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ProjectManagerAgent:
    pm_role: ProjectManagerAgentRole = ProjectManagerAgentRole.MANAGER
    status: ProjectManagerStatus = ProjectManagerStatus.IDLE
    current_task_id: Optional[str] = None
    current_workflow_id: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
