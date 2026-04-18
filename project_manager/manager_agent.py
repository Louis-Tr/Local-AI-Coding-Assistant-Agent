# app/project_manager/manager_agent.py
from __future__ import annotations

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

        # Step 1: Detect or generate global context using index engine
        self.context_management_agents.generate_global_context()

        plan = self._decompose_request(request=request, scope_size=scope_size)
        tasks = (plan or {}).get("tasks", [])
        logger.info("ManagerAgent(%s) generated task count=%s", self.id, len(tasks))

        task_contexts: list[dict[str, Any]] = []
        for index, task_payload in enumerate(tasks):
            query = self._build_context_query(task_payload)
            context_result = self._gather_context(
                task_id=task_payload.get("id", f"task_{index + 1}"),
                query=query,
            )
            task_contexts.append(
                {
                    "task": task_payload,
                    "context": context_result,
                }
            )

        assignment_results = []
        for item in task_contexts:
            assignment_results.append(
                self._assign_task(
                    task_id=item["task"].get("id", ""),
                    target_department=item["task"].get("target_department"),
                )
            )

        self.status = AgentStatus.IDLE
        self.manager_status = ManagerAgentStatus.IDLE
        logger.info("ManagerAgent(%s) request execution finished", self.id)

        return {
            "plan": plan,
            "task_contexts": task_contexts,
            "assignments": assignment_results,
        }

    def _decompose_request(
        self,
        *,
        request: str,
        scope_size: TaskScopeSize,
    ) -> dict[str, Any] | None:
        agent = self._select_available_decomposition_agent()
        if agent is None:
            logger.warning("ManagerAgent(%s) no available decomposition agent", self.id)
            return None
        return agent.decompose(request=request, scope_size=scope_size.value)

    def _gather_context(
        self,
        *,
        task_id: str,
        query: str,
    ) -> dict[str, Any] | None:
        agent = self._select_available_context_agent()
        if agent is None:
            logger.warning("ManagerAgent(%s) no available context agent", self.id)
            return None
        return agent.gather_context(task_id=task_id, query=query)

    def _assign_task(
        self,
        *,
        task_id: str,
        target_department: str | None,
    ) -> dict[str, Any] | None:
        agent = self._select_available_task_management_agent()
        if agent is None:
            logger.warning("ManagerAgent(%s) no available task management agent", self.id)
            return None
        return agent.assign_task(
            task_id=task_id,
            target_department=target_department,
        )

    def _build_context_query(self, task_payload: dict[str, Any]) -> str:
        if self.llm_client is None:
            logger.info(
                "ManagerAgent(%s) building context query without llm_client", self.id
            )
            return task_payload.get("title", "") or task_payload.get("description", "")

        result = self.llm_client.run_task(
            LLMTask(
                name="project_manager.context_query_builder",
                system_context=(
                    "You build a concise repository retrieval query for a coding task."
                ),
                task_prompt=f"Build one concise retrieval query for this task:\n{task_payload}",
                response_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                    },
                    "required": ["query"],
                },
                model=self.model_name,
                metadata={"expect_json": True},
            )
        )
        logger.info("ManagerAgent(%s) context query built using llm_client", self.id)
        return (result.parsed_json or {}).get("query", "")

    def _select_available_decomposition_agent(self) -> TaskDecompositionAgent | None:
        return next(
            (agent for agent in self.task_decomposition_agents if agent.status == AgentStatus.IDLE),
            None,
        )

    def _select_available_context_agent(self) -> ContextManagementAgent | None:
        return next(
            (agent for agent in self.context_management_agents if agent.status == AgentStatus.IDLE),
            None,
        )

    def _select_available_task_management_agent(self) -> TaskManagementAgent | None:
        return next(
            (agent for agent in self.task_management_agents if agent.status == AgentStatus.IDLE),
            None,
        )
