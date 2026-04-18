# app/project_manager/manager_agent.py
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from LLM.client import LLMClient
from LLM.data_class import LLMTask
from common.data_class import Agent, AgentStatus, DepartmentType
from project_manager.context_management_agent import ContextManagementAgent
from project_manager.task_decomposition_agent import (
    TaskDecompositionAgent,
    TaskScopeSize,
)
from project_manager.task_management_agent import TaskManagementAgent


logger = logging.getLogger(__name__)


class ManagerAgentStatus(str, Enum):
    IDLE = "idle"
    COMMUNICATING_WITH_USER = "communicating_with_user"
    ORCHESTRATING = "orchestrating"
    WAITING_FOR_RESPONSE = "waiting_for_response"
    BLOCKED = "blocked"


@dataclass(slots=True)
class ManagerAgent(Agent):
    department_type: DepartmentType = DepartmentType.PROJECT_MANAGER
    status: AgentStatus = AgentStatus.IDLE
    role: str = "manager_agent"

    manager_status: ManagerAgentStatus = ManagerAgentStatus.IDLE

    llm_client: LLMClient | None = None
    model_name: str | None = None

    active_user_request: Optional[str] = None
    active_project_id: Optional[str] = None
    active_workflow_id: Optional[str] = None

    task_decomposition_agents: list[TaskDecompositionAgent] = field(default_factory=list)
    context_management_agents: list[ContextManagementAgent] = field(default_factory=list)
    task_management_agents: list[TaskManagementAgent] = field(default_factory=list)

    managed_task_ids: list[str] = field(default_factory=list)
    communication_log_ids: list[str] = field(default_factory=list)
    linked_agent_ids: list[str] = field(default_factory=list)

    metadata: dict[str, Any] = field(default_factory=dict)

    def execute_project_request(
        self,
        request: str,
        *,
        scope_size: TaskScopeSize = TaskScopeSize.MEDIUM,
    ) -> dict[str, Any]:
        logger.info(
            "ManagerAgent(%s) execute_project_request scope=%s request=%r",
            self.id,
            scope_size.value,
            request,
        )
        self.active_user_request = request
        self.manager_status = ManagerAgentStatus.ORCHESTRATING
        self.status = AgentStatus.WORKING

        try:
            # Step 1: request-level context with refined query
            request_context = self._get_request_level_context(request=request)

            # Step 2: build high-level linear plan
            high_level_plan = self._build_high_level_plan(
                request=request,
                request_context=request_context,
                scope_size=scope_size,
            )

            steps = high_level_plan.get("steps", [])
            logger.info(
                "ManagerAgent(%s) generated high-level step count=%s",
                self.id,
                len(steps),
            )

            # Optional gate: skip deeper decomposition for trivial requests
            should_decompose = self._should_decompose_plan(
                plan=high_level_plan,
                scope_size=scope_size,
            )

            decomposed_steps: list[dict[str, Any]] = []
            if should_decompose:
                for index, step in enumerate(steps, start=1):
                    step_result = self._decompose_plan_step(
                        step=step,
                        step_index=index,
                        scope_size=scope_size,
                    )
                    decomposed_steps.append(step_result)
            else:
                decomposed_steps = self._convert_plan_to_direct_tasks(steps=steps)

            # Step 4: gather task-level context for each task (no query refinement)
            task_contexts: list[dict[str, Any]] = []
            for step_block in decomposed_steps:
                step_id = step_block.get("step_id", "")
                step_title = step_block.get("title", "")
                tasks = step_block.get("tasks", [])

                for task_index, task_payload in enumerate(tasks, start=1):
                    task_id = task_payload.get("id") or f"{step_id}_task_{task_index}"
                    task_payload["id"] = task_id

                    context_result = self._get_task_level_context(
                        task_id=task_id,
                        task_payload=task_payload,
                    )

                    task_contexts.append(
                        {
                            "step_id": step_id,
                            "step_title": step_title,
                            "task": task_payload,
                            "context": context_result,
                        }
                    )

            logger.info(
                "ManagerAgent(%s) generated task count=%s",
                self.id,
                len(task_contexts),
            )

            # Step 5: assign tasks
            assignment_results: list[dict[str, Any]] = []
            for item in task_contexts:
                task_payload = item["task"]
                assignment = self._assign_task(
                    task_id=task_payload.get("id", ""),
                    target_department=task_payload.get("target_department"),
                    task_payload=task_payload,
                    task_context=item.get("context"),
                )
                assignment_results.append(assignment or {})

            return {
                "request": request,
                "request_context": request_context,
                "high_level_plan": high_level_plan,
                "decomposed_steps": decomposed_steps,
                "task_contexts": task_contexts,
                "assignments": assignment_results,
            }

        finally:
            self.status = AgentStatus.IDLE
            self.manager_status = ManagerAgentStatus.IDLE
            logger.info("ManagerAgent(%s) request execution finished", self.id)

    # -------------------------------------------------------------------------
    # Step 1: Request-level context
    # -------------------------------------------------------------------------

    def _get_request_level_context(self, *, request: str) -> dict[str, Any]:
        agent = self._select_available_context_agent()
        if agent is None:
            logger.warning("ManagerAgent(%s) no available context agent", self.id)
            return {
                "request": request,
                "refined_query": request,
                "compact_global_context": None,
                "source": "manager_fallback",
            }

        # Context agent is expected to refine query at request level.
        result = agent.gather_context(task_id="request_level", query=request)
        if result is None:
            return {
                "request": request,
                "refined_query": request,
                "compact_global_context": None,
                "source": "context_agent_empty",
            }
        return result

    # -------------------------------------------------------------------------
    # Step 2: High-level plan
    # -------------------------------------------------------------------------

    def _build_high_level_plan(
        self,
        *,
        request: str,
        request_context: dict[str, Any] | None,
        scope_size: TaskScopeSize,
    ) -> dict[str, Any]:
        if self.llm_client is None:
            logger.info(
                "ManagerAgent(%s) building high-level plan with fallback logic",
                self.id,
            )
            return self._fallback_high_level_plan(
                request=request,
                request_context=request_context,
                scope_size=scope_size,
            )

        result = self.llm_client.run_task(
            LLMTask(
                name="project_manager.high_level_planner",
                system_context=(
                    "You are a software project manager. "
                    "Given a user request and compact repository context, "
                    "return a linear high-level execution plan."
                ),
                task_prompt=(
                    "Build a high-level execution plan for this coding request.\n\n"
                    f"User request:\n{request}\n\n"
                    f"Scope size:\n{scope_size.value}\n\n"
                    f"Compact request context:\n{json.dumps(request_context or {}, indent=2)}\n\n"
                    "Return JSON only."
                ),
                response_schema={
                    "type": "object",
                    "properties": {
                        "summary": {"type": "string"},
                        "steps": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "title": {"type": "string"},
                                    "goal": {"type": "string"},
                                    "depends_on": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                },
                                "required": ["id", "title", "goal", "depends_on"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["summary", "steps"],
                    "additionalProperties": False,
                },
                model=self.model_name,
                metadata={"expect_json": True},
            )
        )

        parsed = result.parsed_json or {}
        if parsed:
            return parsed

        return self._fallback_high_level_plan(
            request=request,
            request_context=request_context,
            scope_size=scope_size,
        )

    def _fallback_high_level_plan(
        self,
        *,
        request: str,
        request_context: dict[str, Any] | None,
        scope_size: TaskScopeSize,
    ) -> dict[str, Any]:
        return {
            "summary": f"Execute request: {request}",
            "steps": [
                {
                    "id": "step_1",
                    "title": "Understand request and affected area",
                    "goal": "Identify the relevant code area, constraints, and likely change surface.",
                    "depends_on": [],
                },
                {
                    "id": "step_2",
                    "title": "Implement required change",
                    "goal": "Apply the necessary code changes for the request.",
                    "depends_on": ["step_1"],
                },
                {
                    "id": "step_3",
                    "title": "Validate and prepare handoff",
                    "goal": "Check correctness, expected outputs, and summarize the result.",
                    "depends_on": ["step_2"],
                },
            ],
            "metadata": {
                "scope_size": scope_size.value,
                "request_context_available": bool(request_context),
                "source": "manager_fallback",
            },
        }

    def _should_decompose_plan(
        self,
        *,
        plan: dict[str, Any],
        scope_size: TaskScopeSize,
    ) -> bool:
        steps = plan.get("steps", [])
        if scope_size in {TaskScopeSize.MEDIUM, TaskScopeSize.LARGE}:
            return True
        return len(steps) > 1

    # -------------------------------------------------------------------------
    # Step 3: Step decomposition
    # -------------------------------------------------------------------------

    def _decompose_plan_step(
        self,
        *,
        step: dict[str, Any],
        step_index: int,
        scope_size: TaskScopeSize,
    ) -> dict[str, Any]:
        agent = self._select_available_decomposition_agent()
        if agent is not None:
            logger.info(
                "ManagerAgent(%s) using decomposition agent for step=%s",
                self.id,
                step.get("id", f"step_{step_index}"),
            )
            result = agent.decompose(
                request=json.dumps(step),
                scope_size=scope_size.value,
            )
            if result:
                return {
                    "step_id": step.get("id", f"step_{step_index}"),
                    "title": step.get("title", f"Step {step_index}"),
                    "goal": step.get("goal", ""),
                    "tasks": result.get("tasks", []),
                    "source": "decomposition_agent",
                }

        logger.info(
            "ManagerAgent(%s) using fallback decomposition for step=%s",
            self.id,
            step.get("id", f"step_{step_index}"),
        )
        return self._fallback_decompose_plan_step(step=step, step_index=step_index)

    def _fallback_decompose_plan_step(
        self,
        *,
        step: dict[str, Any],
        step_index: int,
    ) -> dict[str, Any]:
        step_id = step.get("id", f"step_{step_index}")
        step_title = step.get("title", f"Step {step_index}")
        step_goal = step.get("goal", "")

        return {
            "step_id": step_id,
            "title": step_title,
            "goal": step_goal,
            "tasks": [
                {
                    "id": f"{step_id}_task_1",
                    "title": f"{step_title} - inspect",
                    "description": f"Inspect the codebase and determine what is needed for: {step_goal}",
                    "requirement": [
                        "Understand impacted files/modules",
                        "Identify dependencies and constraints",
                    ],
                    "input": ["step goal", "request context"],
                    "output": ["affected area summary"],
                    "target_department": "analysis",
                },
                {
                    "id": f"{step_id}_task_2",
                    "title": f"{step_title} - execute",
                    "description": f"Execute the main implementation work for: {step_goal}",
                    "requirement": [
                        "Use findings from inspect task",
                        "Keep change aligned with architecture",
                    ],
                    "input": ["affected area summary"],
                    "output": ["implemented change"],
                    "target_department": "implementation",
                },
            ],
            "source": "manager_fallback",
        }

    def _convert_plan_to_direct_tasks(
        self,
        *,
        steps: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        direct_steps: list[dict[str, Any]] = []
        for index, step in enumerate(steps, start=1):
            step_id = step.get("id", f"step_{index}")
            direct_steps.append(
                {
                    "step_id": step_id,
                    "title": step.get("title", f"Step {index}"),
                    "goal": step.get("goal", ""),
                    "tasks": [
                        {
                            "id": f"{step_id}_task_1",
                            "title": step.get("title", f"Step {index}"),
                            "description": step.get("goal", ""),
                            "requirement": [],
                            "input": [],
                            "output": [],
                            "target_department": "implementation",
                        }
                    ],
                    "source": "direct_plan_conversion",
                }
            )
        return direct_steps

    # -------------------------------------------------------------------------
    # Step 4: Task-level context
    # -------------------------------------------------------------------------

    def _get_task_level_context(
        self,
        *,
        task_id: str,
        task_payload: dict[str, Any],
    ) -> dict[str, Any] | None:
        agent = self._select_available_context_agent()
        if agent is None:
            logger.warning("ManagerAgent(%s) no available context agent", self.id)
            return {
                "task_id": task_id,
                "query": task_payload.get("description", "") or task_payload.get("title", ""),
                "source": "manager_fallback",
            }

        # No query refinement here. Use task literally.
        task_query = self._build_task_context_query(task_payload)
        return agent.gather_context(task_id=task_id, query=task_query)

    def _build_task_context_query(self, task_payload: dict[str, Any]) -> str:
        parts: list[str] = []

        if task_payload.get("title"):
            parts.append(str(task_payload["title"]))
        if task_payload.get("description"):
            parts.append(str(task_payload["description"]))

        requirements = task_payload.get("requirement") or []
        if requirements:
            parts.append("Requirements: " + ", ".join(str(item) for item in requirements))

        return "\n".join(parts).strip()

    # -------------------------------------------------------------------------
    # Step 5: Task assignment
    # -------------------------------------------------------------------------

    def _assign_task(
        self,
        *,
        task_id: str,
        target_department: str | None,
        task_payload: dict[str, Any] | None = None,
        task_context: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        agent = self._select_available_task_management_agent()
        if agent is None:
            logger.warning(
                "ManagerAgent(%s) no available task management agent; using placeholder assignment",
                self.id,
            )
            return {
                "task_id": task_id,
                "target_department": target_department or "unassigned",
                "status": "queued",
                "source": "manager_fallback",
                "task_payload": task_payload,
                "task_context": task_context,
            }

        return agent.assign_task(
            task_id=task_id,
            target_department=target_department,
        )

    # -------------------------------------------------------------------------
    # Agent selection
    # -------------------------------------------------------------------------

    def _select_available_decomposition_agent(self) -> TaskDecompositionAgent | None:
        return next(
            (
                agent
                for agent in self.task_decomposition_agents
                if agent.status == AgentStatus.IDLE
            ),
            None,
        )

    def _select_available_context_agent(self) -> ContextManagementAgent | None:
        return next(
            (
                agent
                for agent in self.context_management_agents
                if agent.status == AgentStatus.IDLE
            ),
            None,
        )

    def _select_available_task_management_agent(self) -> TaskManagementAgent | None:
        return next(
            (
                agent
                for agent in self.task_management_agents
                if agent.status == AgentStatus.IDLE
            ),
            None,
        )

    def assign_llm_to_agents(
            self,
            *,
            manager_client: LLMClient | None = None,
            context_client: LLMClient | None = None,
            decompose_client: LLMClient | None = None,
            task_management_client: LLMClient | None = None,
            manager_model: str | None = None,
            context_model: str | None = None,
            decompose_model: str | None = None,
            task_management_model: str | None = None,
    ) -> None:
        if manager_client is not None:
            self.llm_client = manager_client
        if manager_model is not None:
            self.model_name = manager_model

        for agent in self.task_decomposition_agents:
            if decompose_client is not None:
                agent.llm_client = decompose_client
            if decompose_model is not None:
                agent.model_name = decompose_model

        for agent in self.context_management_agents:
            if context_client is not None:
                agent.llm_client = context_client
            if context_model is not None:
                agent.model_name = context_model

        for agent in self.task_management_agents:
            if task_management_client is not None:
                agent.llm_client = task_management_client
            if task_management_model is not None:
                agent.model_name = task_management_model