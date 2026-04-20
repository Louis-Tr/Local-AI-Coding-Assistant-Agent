# common/data_class.py
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class DepartmentType(str, Enum):
    PROJECT_MANAGER = "project_manager"
    DATABASE = "database"
    CODING = "coding"
    REVIEW_TESTING = "review_testing"


class TaskStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    REVIEW = "review"
    COMPLETED = "completed"
    FAILED = "failed"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_REVISION = "needs_revision"


class MessageType(str, Enum):
    REQUEST = "request"
    RESPONSE = "response"
    CONTEXT = "context"
    DECISION = "decision"
    REVIEW = "review"
    ALERT = "alert"


class AgentStatus(str, Enum):
    IDLE = "idle"
    WORKING = "working"
    WAITING = "waiting"
    BLOCKED = "blocked"
    OFFLINE = "offline"


@dataclass(slots=True)
class Department:
    id: str
    name: str
    department_type: DepartmentType
    description: str = ""
    capabilities: list[str] = field(default_factory=list)
    agent_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Message:
    sender: str
    receiver: str
    message_type: MessageType
    content: str
    related_task_id: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ContextPack:
    id: str
    summary: str
    goals: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    relevant_files: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    extra_context: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class DataContract:
    id: str
    name: str
    description: str
    entities: list[str] = field(default_factory=list)
    schemas: dict[str, Any] = field(default_factory=dict)
    constraints: list[str] = field(default_factory=list)
    version: str = "1.0"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TaskSpec:
    id: str
    title: str
    description: str
    owner_department: DepartmentType
    status: TaskStatus = TaskStatus.PENDING
    dependencies: list[str] = field(default_factory=list)
    required_context_ids: list[str] = field(default_factory=list)
    required_contract_ids: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)
    priority: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class WorkflowStep:
    step_id: str
    name: str
    department: DepartmentType
    description: str
    depends_on: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class WorkflowDefinition:
    id: str
    name: str
    description: str
    steps: list[WorkflowStep] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ImplementationResult:
    task_id: str
    department: DepartmentType
    summary: str
    changed_files: list[str] = field(default_factory=list)
    outputs: dict[str, Any] = field(default_factory=dict)
    blockers: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ReviewReport:
    task_id: str
    reviewer_department: DepartmentType
    approval_status: ApprovalStatus
    summary: str
    issues: list[str] = field(default_factory=list)
    suggested_changes: list[str] = field(default_factory=list)
    test_results: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SharedState:
    user_goal: str
    agents: dict[str, Agent] = field(default_factory=dict)
    context_packs: dict[str, ContextPack] = field(default_factory=dict)
    data_contracts: dict[str, DataContract] = field(default_factory=dict)
    tasks: dict[str, TaskSpec] = field(default_factory=dict)
    workflow_definitions: dict[str, WorkflowDefinition] = field(default_factory=dict)
    implementation_results: dict[str, ImplementationResult] = field(
        default_factory=dict
    )
    review_reports: dict[str, ReviewReport] = field(default_factory=dict)
    messages: list[Message] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Agent:
    id: str
    name: str
    department_type: DepartmentType
    description: str = ""
    status: AgentStatus = AgentStatus.IDLE
    role: str = ""
    capabilities: list[str] = field(default_factory=list)
    assigned_task_id: Optional[str] = None
    active_workflow_id: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
