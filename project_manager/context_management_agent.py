from __future__ import annotations

import logging
from dataclasses import dataclass, field, asdict, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Optional

from LLM.client import LLMClient
from common.data_class import Agent, AgentStatus, DepartmentType
from indexing_engine import IndexEngine

logger = logging.getLogger(__name__)


class ContextManagementAgentStatus(str, Enum):
    IDLE = "idle"
    ANALYZING_TASK = "analyzing_task"
    BUILDING_INDEX = "building_index"
    GENERATING_GLOBAL_CONTEXT = "generating_global_context"
    SELECTING_CONTEXT = "selecting_context"
    SEARCHING_CONTEXT = "searching_context"
    RETRIEVING_CONTEXT = "retrieving_context"
    ASSEMBLING_CONTEXT = "assembling_context"
    WAITING_FOR_INPUT = "waiting_for_input"
    BLOCKED = "blocked"


@dataclass(slots=True, frozen=True)
class ContextManagementAgentConfig:
    model: str
    system_instruction: str
    context_response_schema: dict[str, Any]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ContextManagementAgentConfig":
        model = str(data.get("model", "")).strip()
        if not model:
            raise ValueError(
                "context_management_agent config is missing required field 'model'."
            )

        response_schema = data.get("context_response_schema")
        if not isinstance(response_schema, dict) or not response_schema:
            raise ValueError(
                "context_management_agent config is missing valid 'context_response_schema'."
            )

        return cls(
            model=model,
            system_instruction=str(data.get("system_instruction", "")).strip(),
            context_response_schema=dict(response_schema),
        )


@dataclass(slots=True)
class ContextManagementAgent(Agent):
    department_type: DepartmentType = DepartmentType.PROJECT_MANAGER
    status: AgentStatus = AgentStatus.IDLE
    role: str = "context_management_agent"

    llm_client: LLMClient | None = None
    model_name: str | None = None
    index_engine: IndexEngine | None = None
    system_instruction: str = ""
    context_response_schema: dict[str, Any] = field(default_factory=dict)

    context_status: ContextManagementAgentStatus = ContextManagementAgentStatus.IDLE

    active_project_id: Optional[str] = None
    active_workflow_id: Optional[str] = None
    active_task_id: Optional[str] = None
    active_query: Optional[str] = None

    index_built: bool = False
    global_context: dict[str, Any] | None = None

    produced_context_ids: list[str] = field(default_factory=list)
    relevant_file_paths: list[str] = field(default_factory=list)
    retrieval_notes: list[str] = field(default_factory=list)

    compact_global_context: dict[str, Any] | None = None
    compact_global_context_key: str | None = None

    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def build_from_config(
        cls,
        *,
        config: Mapping[str, Any],
        llm_client: LLMClient | None,
        agent_id: str | None = None,
        metadata: Optional[dict[str, Any]] = None,
        index_engine: IndexEngine | None = None,
    ) -> "ContextManagementAgent":
        parsed = ContextManagementAgentConfig.from_dict(config)
        return cls(
            id=agent_id,
            name="context_management_agent",
            llm_client=llm_client,
            model_name=parsed.model,
            index_engine=index_engine,
            system_instruction=parsed.system_instruction,
            context_response_schema=parsed.context_response_schema,
            metadata=metadata or {},
        )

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

    def start_generate_global_context(self) -> None:
        self.context_status = ContextManagementAgentStatus.GENERATING_GLOBAL_CONTEXT
        self.status = AgentStatus.WORKING

    def start_selecting_context(self) -> None:
        self.context_status = ContextManagementAgentStatus.SELECTING_CONTEXT
        self.status = AgentStatus.WORKING

    def start_search(self) -> None:
        self.context_status = ContextManagementAgentStatus.SEARCHING_CONTEXT
        self.status = AgentStatus.WORKING

    def start_retrieval(self) -> None:
        self.context_status = ContextManagementAgentStatus.RETRIEVING_CONTEXT
        self.status = AgentStatus.WORKING

    def start_assembly(self) -> None:
        self.context_status = ContextManagementAgentStatus.ASSEMBLING_CONTEXT
        self.status = AgentStatus.WORKING

    def wait_for_input(self) -> None:
        self.context_status = ContextManagementAgentStatus.WAITING_FOR_INPUT
        self.status = AgentStatus.WAITING

    def mark_blocked(self) -> None:
        self.context_status = ContextManagementAgentStatus.BLOCKED
        self.status = AgentStatus.BLOCKED

    def mark_index_built(self) -> None:
        self.index_built = True

    def reset(self) -> None:
        self.context_status = ContextManagementAgentStatus.IDLE
        self.status = AgentStatus.IDLE
        self.assigned_task_id = None
        self.active_task_id = None
        self.active_query = None

    def add_context_id(self, context_id: str) -> None:
        if context_id not in self.produced_context_ids:
            self.produced_context_ids.append(context_id)

    def add_relevant_file(self, file_path: str) -> None:
        if file_path not in self.relevant_file_paths:
            self.relevant_file_paths.append(file_path)

    def add_note(self, note: str) -> None:
        self.retrieval_notes.append(note)

    def _ensure_index_ready(self) -> bool:
        if self.index_engine is None:
            logger.warning("ContextManagementAgent(%s) missing index_engine", self.id)
            return False

        if self.index_built:
            return True

        self.start_index_build()
        logger.info("ContextManagementAgent(%s) building indexes", self.id)
        self.index_engine.build_indexes()
        self.mark_index_built()
        return True

    def _build_compact_global_context_key(self) -> str:
        if self.index_engine is None:
            return "no_index_engine"
        return str(self.index_engine.config.index_dir_path)

    def _to_plain_data(self, value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, Path):
            return str(value)
        if isinstance(value, dict):
            return {str(k): self._to_plain_data(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [self._to_plain_data(v) for v in value]
        if is_dataclass(value):
            return self._to_plain_data(asdict(value))
        if hasattr(value, "__dict__"):
            return self._to_plain_data(vars(value))
        return str(value)

    def _json_safe_result(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._to_plain_data(payload)

    def generate_global_context(self) -> dict[str, Any] | None:
        logger.info("ContextManagementAgent(%s) generate_global_context", self.id)
        if not self._ensure_index_ready():
            return None

        self.start_generate_global_context()
        queries = [
            "main entrypoint application flow",
            "core services and business logic",
            "important tests and validation flow",
        ]

        retrievals = [self.index_engine.retrieve(query) for query in queries]
        assemblies = [self.index_engine.assemble(query) for query in queries]

        self.global_context = self._json_safe_result(
            {
                "queries": queries,
                "retrievals": retrievals,
                "assemblies": assemblies,
            }
        )

        self.reset()
        return self.global_context

    def generate_compact_global_context(self) -> dict[str, Any] | None:
        logger.info(
            "ContextManagementAgent(%s) generate_compact_global_context", self.id
        )
        if not self._ensure_index_ready():
            return None

        queries = ["main entrypoint", "core services", "test flow"]
        summary: dict[str, Any] = {
            "repo_summary": "",
            "entrypoints": [],
            "core_modules": [],
            "test_modules": [],
            "conventions": [],
        }

        seen_files: set[str] = set()
        for query in queries:
            retrieval = self.index_engine.retrieve(query)
            candidates = getattr(retrieval, "candidates", [])[:3]
            for candidate in candidates:
                file_path = getattr(candidate, "file_path", "")
                if not file_path or file_path in seen_files:
                    continue
                seen_files.add(file_path)
                lowered = file_path.lower()
                if "test" in lowered:
                    summary["test_modules"].append(file_path)
                elif "app" in lowered or "api" in lowered:
                    summary["entrypoints"].append(file_path)
                else:
                    summary["core_modules"].append(file_path)

        summary["entrypoints"] = summary["entrypoints"][:3]
        summary["core_modules"] = summary["core_modules"][:5]
        summary["test_modules"] = summary["test_modules"][:3]
        summary["repo_summary"] = (
            f"Entrypoints: {', '.join(summary['entrypoints']) or 'N/A'} | "
            f"Core: {', '.join(summary['core_modules']) or 'N/A'} | "
            f"Tests: {', '.join(summary['test_modules']) or 'N/A'}"
        )

        self.compact_global_context = summary
        self.compact_global_context_key = self._build_compact_global_context_key()
        self.reset()
        return summary

    def get_compact_global_context(self) -> dict[str, Any] | None:
        cache_key = self._build_compact_global_context_key()
        if (
            self.compact_global_context is not None
            and self.compact_global_context_key == cache_key
        ):
            return self.compact_global_context
        return self.generate_compact_global_context()

    def get_initial_analysis_context(
        self,
        *,
        request: str,
        mode: str = "compact",
    ) -> dict[str, Any] | None:
        logger.info(
            "ContextManagementAgent(%s) get_initial_analysis_context mode=%s",
            self.id,
            mode,
        )
        self.set_active_task(f"initial_analysis_{mode}")
        self.set_query(request)
        try:
            if mode == "compact":
                compact = self.get_compact_global_context()
                return self._json_safe_result(
                    {
                        "request": request,
                        "context_mode": "compact",
                        "compact_global_context": compact,
                        "source": "context_agent",
                    }
                )

            global_context = self.generate_global_context()
            return self._json_safe_result(
                {
                    "request": request,
                    "context_mode": "global",
                    "global_context": global_context,
                    "source": "context_agent",
                }
            )
        finally:
            self.reset()

    def search_context(self, query: str) -> dict[str, Any] | None:
        logger.info(
            "ContextManagementAgent(%s) search_context query=%r", self.id, query
        )
        self.set_query(query)
        if not self._ensure_index_ready():
            return None

        self.start_search()
        retrieval = self.index_engine.retrieve(query)
        self.reset()
        return self._json_safe_result({"query": query, "retrieval": retrieval})

    def retrieve_context(self, query: str) -> dict[str, Any] | None:
        logger.info(
            "ContextManagementAgent(%s) retrieve_context query=%r", self.id, query
        )
        self.set_query(query)
        if not self._ensure_index_ready():
            return None

        self.start_retrieval()
        retrieval = self.index_engine.retrieve(query)
        self.start_assembly()
        assembly = self.index_engine.assemble(query)
        self.reset()
        return self._json_safe_result(
            {
                "query": query,
                "retrieval": retrieval,
                "assembly": assembly,
            }
        )

    def gather_context(self, task_id: str, query: str) -> dict[str, Any] | None:
        self.set_active_task(task_id)
        self.set_query(query)
        try:
            if not self._ensure_index_ready():
                return None

            compact_global_context = self.get_compact_global_context()
            context_result = self.retrieve_context(query)
            if context_result is None:
                return self._json_safe_result(
                    {
                        "task_id": task_id,
                        "request": query,
                        "refined_query": query,
                        "compact_global_context": compact_global_context,
                        "retrieval": None,
                        "assembly": None,
                        "source": "context_agent_empty",
                    }
                )

            return self._json_safe_result(
                {
                    "task_id": task_id,
                    "request": query,
                    "refined_query": query,
                    "compact_global_context": compact_global_context,
                    "retrieval": context_result.get("retrieval"),
                    "assembly": context_result.get("assembly"),
                    "source": "context_agent",
                }
            )
        finally:
            self.reset()
