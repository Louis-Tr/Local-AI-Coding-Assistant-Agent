# app/project_manager/context_management_agent.py
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from LLM.client import LLMClient
from common import Agent, AgentStatus, DepartmentType
from indexing_engine import IndexEngine

logger = logging.getLogger(__name__)


class ContextManagementAgentStatus(str, Enum):
    IDLE = "idle"
    ANALYZING_TASK = "analyzing_task"
    BUILDING_INDEX = "building_index"
    RETRIEVING_CONTEXT = "retrieving_context"
    ASSEMBLING_CONTEXT = "assembling_context"
    WAITING_FOR_INPUT = "waiting_for_input"
    BLOCKED = "blocked"


@dataclass(slots=True)
class ContextManagementAgent(Agent):
    department_type: DepartmentType = DepartmentType.PROJECT_MANAGER
    status: AgentStatus = AgentStatus.IDLE
    role: str = "context_management_agent"
    llm_client: LLMClient | None = None
    model_name: str | None = None
    index_engine: IndexEngine | None = None

    context_status: ContextManagementAgentStatus = (
        ContextManagementAgentStatus.IDLE
    )

    active_project_id: Optional[str] = None
    active_workflow_id: Optional[str] = None
    active_task_id: Optional[str] = None
    active_query: Optional[str] = None

    index_built: bool = False
    produced_context_ids: list[str] = field(default_factory=list)
    relevant_file_paths: list[str] = field(default_factory=list)
    retrieval_notes: list[str] = field(default_factory=list)

    metadata: dict[str, Any] = field(default_factory=dict)

    def set_active_task(self, task_id: str) -> None:
        self.active_task_id = task_id
        self.assigned_task_id = task_id
        self.context_status = ContextManagementAgentStatus.ANALYZING_TASK
        self.status = AgentStatus.WORKING

    def set_query(self, query: str) -> None:
        self.active_query = query

    def start_index_build(self) -> None:
        self.context_status = ContextManagementAgentStatus.BUILDING_INDEX
        self.status = AgentStatus.WORKING

    def mark_index_built(self) -> None:
        self.index_built = True

    def start_retrieval(self) -> None:
        self.context_status = ContextManagementAgentStatus.RETRIEVING_CONTEXT
        self.status = AgentStatus.WORKING

    def start_assembly(self) -> None:
        self.context_status = ContextManagementAgentStatus.ASSEMBLING_CONTEXT
        self.status = AgentStatus.WORKING

    def add_context_id(self, context_id: str) -> None:
        if context_id not in self.produced_context_ids:
            self.produced_context_ids.append(context_id)

    def add_relevant_file(self, file_path: str) -> None:
        if file_path not in self.relevant_file_paths:
            self.relevant_file_paths.append(file_path)

    def add_note(self, note: str) -> None:
        self.retrieval_notes.append(note)

    def wait_for_input(self) -> None:
        self.context_status = ContextManagementAgentStatus.WAITING_FOR_INPUT
        self.status = AgentStatus.WAITING

    def mark_blocked(self) -> None:
        self.context_status = ContextManagementAgentStatus.BLOCKED
        self.status = AgentStatus.BLOCKED

    def reset(self) -> None:
        self.context_status = ContextManagementAgentStatus.IDLE
        self.status = AgentStatus.IDLE
        self.assigned_task_id = None
        self.active_task_id = None
        self.active_query = None

    def gather_context(self, task_id: str, query: str) -> dict[str, Any] | None:
        logger.info(
            "ContextManagementAgent(%s) gather_context task_id=%s query=%r",
            self.id,
            task_id,
            query,
        )
        self.set_active_task(task_id)
        self.set_query(query)

        if self.index_engine is None:
            logger.warning("ContextManagementAgent(%s) missing index_engine", self.id)
            return None

        if not self.index_built:
            self.start_index_build()
            logger.info("ContextManagementAgent(%s) building indexes", self.id)
            self.index_engine.build_indexes()
            self.mark_index_built()

        self.start_retrieval()
        logger.info("ContextManagementAgent(%s) retrieving context", self.id)
        retrieval = self.index_engine.retrieve(query)

        self.start_assembly()
        logger.info("ContextManagementAgent(%s) assembling context", self.id)
        assembly = self.index_engine.assemble(query)

        self.reset()
        logger.info("ContextManagementAgent(%s) completed gather_context", self.id)
        return {
            "query": query,
            "retrieval": retrieval,
            "assembly": assembly,
        }
