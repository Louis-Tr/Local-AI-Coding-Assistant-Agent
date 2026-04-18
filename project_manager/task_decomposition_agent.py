from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from LLM.client import LLMClient
from LLM.data_class import LLMTask
from common.data_class import Agent, AgentStatus, DepartmentType

logger = logging.getLogger(__name__)


class TaskDecompositionAgentStatus(str, Enum):
    IDLE = "idle"
    ANALYZING_STEP = "analyzing_step"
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
    active_step_id: Optional[str] = None

    produced_task_ids: list[str] = field(default_factory=list)
    dependency_task_ids: list[str] = field(default_factory=list)
    decomposition_notes: list[str] = field(default_factory=list)

    metadata: dict[str, Any] = field(default_factory=dict)

    def set_user_request(self, request: str) -> None:
        self.active_user_request = request
        self.decomposition_status = TaskDecompositionAgentStatus.ANALYZING_STEP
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
        self.active_step_id = None
        self.produced_task_ids.clear()
        self.dependency_task_ids.clear()
        self.decomposition_notes.clear()

    def decompose_step(
        self,
        *,
        step: dict[str, Any],
        scope_size: str,
    ) -> dict[str, Any]:
        """
        Decompose one high-level plan step into assignment-ready tasks.
        Returns a step block:
        {
            "step_id": "...",
            "title": "...",
            "goal": "...",
            "tasks": [...],
            "source": "..."
        }
        """
        step_id = str(step.get("id", "step_unknown"))
        step_title = str(step.get("title", "Untitled step"))
        step_goal = str(step.get("goal", "")).strip()

        logger.info(
            "TaskDecompositionAgent(%s) decompose_step step_id=%s scope_size=%s",
            self.id,
            step_id,
            scope_size,
        )

        self.active_step_id = step_id
        self.active_user_request = step_goal or step_title
        self.decomposition_status = TaskDecompositionAgentStatus.ANALYZING_STEP
        self.status = AgentStatus.WORKING

        try:
            if self.llm_client is None:
                logger.warning(
                    "TaskDecompositionAgent(%s) missing llm_client, using fallback",
                    self.id,
                )
                return self._fallback_decompose_step(step=step)

            self.start_decomposition()

            task = LLMTask(
                name="project_manager.task_decomposition",
                system_context=(
                    "You are a software task decomposition agent. "
                    "Break one high-level implementation step into small, execution-ready tasks. "
                    "Tasks must be concrete, ordered, dependency-safe, and assignable to a target department."
                ),
                task_prompt=(
                    "Decompose this high-level plan step into implementation-ready tasks.\n\n"
                    f"Scope size:\n{scope_size}\n\n"
                    f"Step JSON:\n{json.dumps(step, indent=2)}\n\n"
                    "Rules:\n"
                    "1. Return only tasks needed to execute this step.\n"
                    "2. Prefer concrete engineering tasks, not vague planning tasks.\n"
                    "3. Use deterministic task ids derived from the step id.\n"
                    "4. depends_on must reference only task ids in this same step.\n"
                    "5. target_department must be one of: analysis, implementation, testing, architecture, infrastructure.\n"
                    "6. Keep tasks linear unless true parallelism is obvious.\n"
                    "7. Do not invent unrelated work.\n"
                    "Return JSON only."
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
                                    "requirement": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                    "input": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                    "output": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                    "depends_on": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                    "target_department": {"type": "string"},
                                },
                                "required": [
                                    "id",
                                    "title",
                                    "description",
                                    "requirement",
                                    "input",
                                    "output",
                                    "depends_on",
                                    "target_department",
                                ],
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
            parsed = result.parsed_json or {}
            tasks = parsed.get("tasks", [])

            if not tasks:
                logger.warning(
                    "TaskDecompositionAgent(%s) empty decomposition result, using fallback",
                    self.id,
                )
                return self._fallback_decompose_step(step=step)

            normalized_tasks = self._normalize_tasks(step_id=step_id, tasks=tasks)

            for task_item in normalized_tasks:
                self.add_produced_task(task_item["id"])

            logger.info(
                "TaskDecompositionAgent(%s) decomposition finished step_id=%s task_count=%s",
                self.id,
                step_id,
                len(normalized_tasks),
            )

            return {
                "step_id": step_id,
                "title": step_title,
                "goal": step_goal,
                "tasks": normalized_tasks,
                "source": "task_decomposition_agent",
            }

        except Exception:
            logger.exception(
                "TaskDecompositionAgent(%s) failed during decomposition for step_id=%s",
                self.id,
                step_id,
            )
            return self._fallback_decompose_step(step=step)
        finally:
            self.reset()

    def decompose(self, request: str, scope_size: str) -> dict[str, Any]:
        """
        Backward-compatible wrapper for existing manager usage.
        Accepts a JSON-encoded step or plain text fallback.
        """
        try:
            step = json.loads(request)
            if isinstance(step, dict):
                return self.decompose_step(step=step, scope_size=scope_size)
        except Exception:
            logger.debug(
                "TaskDecompositionAgent(%s) request was not JSON step payload",
                self.id,
            )

        fallback_step = {
            "id": "step_1",
            "title": "Decomposed request",
            "goal": request,
            "depends_on": [],
        }
        return self.decompose_step(step=fallback_step, scope_size=scope_size)

    def _normalize_tasks(
        self,
        *,
        step_id: str,
        tasks: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        valid_departments = {
            "analysis",
            "implementation",
            "testing",
            "architecture",
            "infrastructure",
        }

        normalized: list[dict[str, Any]] = []
        generated_ids: list[str] = []

        for index, task in enumerate(tasks, start=1):
            task_id = str(task.get("id") or f"{step_id}_task_{index}")
            generated_ids.append(task_id)

            department = str(task.get("target_department") or "implementation").strip()
            if department not in valid_departments:
                department = "implementation"

            normalized.append(
                {
                    "id": task_id,
                    "title": str(task.get("title") or f"Task {index}"),
                    "description": str(task.get("description") or ""),
                    "requirement": self._to_string_list(task.get("requirement")),
                    "input": self._to_string_list(task.get("input")),
                    "output": self._to_string_list(task.get("output")),
                    "depends_on": self._to_string_list(task.get("depends_on")),
                    "target_department": department,
                }
            )

        valid_ids = set(generated_ids)
        for index, task in enumerate(normalized):
            filtered_dependencies = [
                dep for dep in task["depends_on"]
                if dep in valid_ids and dep != task["id"]
            ]

            # If model omitted dependencies but ordering implies linear flow, enforce it.
            if not filtered_dependencies and index > 0:
                filtered_dependencies = [normalized[index - 1]["id"]]

            task["depends_on"] = filtered_dependencies

        return normalized

    def _fallback_decompose_step(self, *, step: dict[str, Any]) -> dict[str, Any]:
        step_id = str(step.get("id", "step_unknown"))
        step_title = str(step.get("title", "Untitled step"))
        step_goal = str(step.get("goal", "")).strip()

        tasks = [
            {
                "id": f"{step_id}_task_1",
                "title": f"{step_title} - inspect",
                "description": (
                    f"Inspect the impacted code paths, interfaces, and constraints for: {step_goal}"
                ),
                "requirement": [
                    "Identify relevant files/modules",
                    "Identify dependencies and risks",
                ],
                "input": ["step goal", "request context"],
                "output": ["affected area summary"],
                "depends_on": [],
                "target_department": "analysis",
            },
            {
                "id": f"{step_id}_task_2",
                "title": f"{step_title} - implement",
                "description": (
                    f"Implement the required code changes for: {step_goal}"
                ),
                "requirement": [
                    "Use findings from inspection",
                    "Keep change aligned with current architecture",
                ],
                "input": ["affected area summary"],
                "output": ["implemented change"],
                "depends_on": [f"{step_id}_task_1"],
                "target_department": "implementation",
            },
            {
                "id": f"{step_id}_task_3",
                "title": f"{step_title} - validate",
                "description": (
                    f"Validate behavior and confirm the change is complete for: {step_goal}"
                ),
                "requirement": [
                    "Check correctness",
                    "Confirm expected outcome",
                ],
                "input": ["implemented change"],
                "output": ["validation summary"],
                "depends_on": [f"{step_id}_task_2"],
                "target_department": "testing",
            },
        ]

        return {
            "step_id": step_id,
            "title": step_title,
            "goal": step_goal,
            "tasks": tasks,
            "source": "task_decomposition_fallback",
        }

    @staticmethod
    def _to_string_list(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item) for item in value if item is not None]
        return [str(value)]