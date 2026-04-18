from __future__ import annotations

import logging
from dataclasses import dataclass, field, asdict, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from LLM.client import LLMClient
from LLM.data_class import LLMTask
from common import Agent, AgentStatus, DepartmentType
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


@dataclass(slots=True)
class ContextManagementAgent(Agent):
    # -------------------------------------------------------------------------
    # Identity / agent config
    # -------------------------------------------------------------------------
    department_type: DepartmentType = DepartmentType.PROJECT_MANAGER
    status: AgentStatus = AgentStatus.IDLE
    role: str = "context_management_agent"

    llm_client: LLMClient | None = None
    model_name: str | None = None
    index_engine: IndexEngine | None = None

    # -------------------------------------------------------------------------
    # Runtime state
    # -------------------------------------------------------------------------
    context_status: ContextManagementAgentStatus = (
        ContextManagementAgentStatus.IDLE
    )

    active_project_id: Optional[str] = None
    active_workflow_id: Optional[str] = None
    active_task_id: Optional[str] = None
    active_query: Optional[str] = None

    index_built: bool = False
    global_context: dict[str, Any] | None = None

    # -------------------------------------------------------------------------
    # Retrieval outputs / tracking
    # -------------------------------------------------------------------------
    produced_context_ids: list[str] = field(default_factory=list)
    relevant_file_paths: list[str] = field(default_factory=list)
    retrieval_notes: list[str] = field(default_factory=list)

    compact_global_context: dict[str, Any] | None = None
    compact_global_context_key: str | None = None

    metadata: dict[str, Any] = field(default_factory=dict)

    # =========================================================================
    # State transitions
    # =========================================================================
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
        self.context_status = (
            ContextManagementAgentStatus.GENERATING_GLOBAL_CONTEXT
        )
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

    # =========================================================================
    # Tracking helpers
    # =========================================================================
    def add_context_id(self, context_id: str) -> None:
        if context_id not in self.produced_context_ids:
            self.produced_context_ids.append(context_id)

    def add_relevant_file(self, file_path: str) -> None:
        if file_path not in self.relevant_file_paths:
            self.relevant_file_paths.append(file_path)

    def add_note(self, note: str) -> None:
        self.retrieval_notes.append(note)

    # =========================================================================
    # Core guards / infrastructure
    # =========================================================================
    def _ensure_index_ready(self) -> bool:
        if self.index_engine is None:
            logger.warning(
                "ContextManagementAgent(%s) missing index_engine",
                self.id,
            )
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

    # =========================================================================
    # Task formatting / query selection
    # =========================================================================

    def _should_refine_query_with_llm(self, task: dict[str, Any]) -> bool:
        return bool(task.get("needs_query_refinement", False))

    def _task_to_text(self, task: dict[str, Any]) -> str:
        title = task.get("title", "")
        description = task.get("description", "")
        target_department = task.get("target_department", "")
        acceptance_criteria = task.get("acceptance_criteria", [])

        parts = [
            f"title: {title}",
            f"description: {description}",
            f"target_department: {target_department}",
        ]

        if acceptance_criteria:
            parts.append("acceptance_criteria:")
            parts.extend(f"- {item}" for item in acceptance_criteria)

        return "\n".join(parts)

    def _build_fallback_task_query(self, task: dict[str, Any]) -> str:
        fallback_query = " ".join(
            filter(
                None,
                [
                    str(task.get("title", "")).strip(),
                    str(task.get("description", "")).strip(),
                ],
            )
        ).strip()

        if fallback_query:
            return fallback_query

        return f"task {task.get('id', '')}".strip()

    def _select_task_query(self, task: dict[str, Any]) -> str:
        fallback_query = self._build_fallback_task_query(task)

        if self.llm_client is None:
            return fallback_query

        self.start_selecting_context()

        task_text = self._task_to_text(task)
        compact_global_context = self.get_compact_global_context()
        global_context_text = (
            str(compact_global_context) if compact_global_context else "None"
        )

        llm_task = LLMTask(
            name="project_manager.context_selection",
            system_context=(
                "You are a repository context selector.\n"
                "Your job is to produce one short retrieval query for code search.\n"
                "Return only terms useful for finding implementation code.\n"
                "Do not include explanations, file paths, folder names, "
                "programming languages, or testing terms unless the task "
                "explicitly asks for tests.\n"
                "Prefer 4 to 8 keywords total.\n"
                "Focus on module names, domain terms, payload terms, and "
                "API/service concepts."
            ),
            task_prompt=(
                f"Task:\n{task_text}\n\n"
                f"Global context:\n{global_context_text}\n\n"
                "Return a focused repository retrieval query."
            ),
            response_schema={
                "type": "object",
                "properties": {
                    "refined_query": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["refined_query", "reason"],
                "additionalProperties": False,
            },
            model=self.model_name,
            metadata={"expect_json": True},
        )

        result = self.llm_client.run_task(llm_task)

        logger.info(
            "ContextManagementAgent(%s) context selection raw response: %r",
            self.id,
            result.response.content,
        )

        parsed = result.parsed_json or {}
        refined_query = str(parsed.get("refined_query", "")).strip()
        reason = str(parsed.get("reason", "")).strip()

        if reason:
            self.add_note(reason)

        return refined_query or fallback_query

    def _build_fallback_query(self, task: dict[str, Any]) -> str:
        return " ".join(
            filter(
                None,
                [
                    str(task.get("title", "")).strip(),
                    str(task.get("description", "")).strip(),
                ],
            )
        ).strip()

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

    # =========================================================================
    # Candidate summarization / selection
    # =========================================================================
    def _summarize_candidates_for_selection(
        self,
        retrieval: Any,
    ) -> list[dict[str, Any]]:
        candidates = getattr(retrieval, "candidates", []) or []
        summarized: list[dict[str, Any]] = []

        for rank, candidate in enumerate(candidates, start=1):
            text = getattr(candidate, "text", "") or ""
            summarized.append(
                {
                    "rank": rank,
                    "id": getattr(candidate, "id", ""),
                    "file_path": getattr(candidate, "file_path", ""),
                    "symbol_id": getattr(candidate, "symbol_id", ""),
                    "chunk_type": getattr(candidate, "chunk_type", ""),
                    "score": getattr(candidate, "score", 0.0),
                    "preview": text[:300],
                }
            )

        return summarized

    def _select_candidate_ids(
        self,
        *,
        task: dict[str, Any],
        candidate_summaries: list[dict[str, Any]],
    ) -> list[str]:
        if not candidate_summaries:
            return []

        fallback_ids = [
            item["id"]
            for item in candidate_summaries[:5]
            if item.get("id")
        ]

        if self.llm_client is None:
            return fallback_ids

        task_text = self._task_to_text(task)
        global_context_text = (
            str(self.global_context) if self.global_context else "None"
        )

        llm_task = LLMTask(
            name="project_manager.context_candidate_selection",
            system_context=(
                "You are a repository context selector.\n"
                "Given a coding task, global repository context, and retrieved "
                "code candidates, choose only the most relevant candidates for "
                "implementation.\n"
                "Prefer implementation code over tests unless the task "
                "explicitly asks for tests.\n"
                "Prefer service, API, schema, and core logic relevant to the "
                "task.\n"
                "Return only the ids of the best candidates."
            ),
            task_prompt=(
                f"Task:\n{task_text}\n\n"
                f"Global context:\n{global_context_text}\n\n"
                f"Candidate summaries:\n{candidate_summaries}\n\n"
                "Select the 3 to 5 most relevant candidate ids."
            ),
            response_schema={
                "type": "object",
                "properties": {
                    "selected_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "reason": {"type": "string"},
                },
                "required": ["selected_ids", "reason"],
                "additionalProperties": False,
            },
            model=self.model_name,
            metadata={"expect_json": True},
        )

        result = self.llm_client.run_task(llm_task)
        parsed = result.parsed_json or {}

        selected_ids = parsed.get("selected_ids", [])
        reason = str(parsed.get("reason", "")).strip()

        if reason:
            self.add_note(reason)

        if not isinstance(selected_ids, list):
            return fallback_ids

        normalized_ids = [str(x) for x in selected_ids if str(x).strip()]
        return normalized_ids or fallback_ids

    def _filter_candidates_by_id(
        self,
        retrieval: Any,
        selected_ids: list[str],
    ) -> list[Any]:
        if not selected_ids:
            return []

        selected_set = set(selected_ids)
        candidates = getattr(retrieval, "candidates", []) or []

        return [
            candidate
            for candidate in candidates
            if getattr(candidate, "id", "") in selected_set
        ]

    # =========================================================================
    # Global context generation
    # =========================================================================
    def generate_global_context(self) -> dict[str, Any] | None:
        logger.info(
            "ContextManagementAgent(%s) generate_global_context",
            self.id,
        )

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

        self.global_context = self._json_safe_result({
            "queries": queries,
            "retrievals": retrievals,
            "assemblies": assemblies,
        })

        self.reset()
        logger.info(
            "ContextManagementAgent(%s) generated global context",
            self.id,
        )
        return self.global_context

    def generate_compact_global_context(self) -> dict[str, Any] | None:
        logger.info(
            "ContextManagementAgent(%s) generate_compact_global_context",
            self.id,
        )

        if not self._ensure_index_ready():
            return None

        queries = [
            "main entrypoint",
            "core services",
            "test flow",
        ]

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
        self.compact_global_context_key = (
            self._build_compact_global_context_key()
        )

        logger.info(
            "ContextManagementAgent(%s) generated compact global context",
            self.id,
        )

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

    # =========================================================================
    # Public retrieval APIs
    # =========================================================================
    def search_context(self, query: str) -> dict[str, Any] | None:
        logger.info(
            "ContextManagementAgent(%s) search_context query=%r",
            self.id,
            query,
        )
        self.set_query(query)

        if not self._ensure_index_ready():
            return None

        self.start_search()
        retrieval = self.index_engine.retrieve(query)

        self.reset()
        logger.info(
            "ContextManagementAgent(%s) completed search_context",
            self.id,
        )
        return self._json_safe_result({
            "query": query,
            "retrieval": retrieval,
        })

    def retrieve_context(self, query: str) -> dict[str, Any] | None:
        logger.info(
            "ContextManagementAgent(%s) retrieve_context query=%r",
            self.id,
            query,
        )
        self.set_query(query)

        if not self._ensure_index_ready():
            return None

        self.start_retrieval()
        retrieval = self.index_engine.retrieve(query)

        self.start_assembly()
        assembly = self.index_engine.assemble(query)

        self.reset()
        logger.info(
            "ContextManagementAgent(%s) completed retrieve_context",
            self.id,
        )
        return self._json_safe_result({
            "query": query,
            "retrieval": retrieval,
            "assembly": assembly,
        })

    def build_task_context(self, task: dict[str, Any]) -> dict[str, Any] | None:
        task_id = str(task.get("id", "")).strip()
        if not task_id:
            logger.warning(
                "ContextManagementAgent(%s) task missing id",
                self.id,
            )
            return None

        logger.info(
            "ContextManagementAgent(%s) build_task_context task_id=%s",
            self.id,
            task_id,
        )

        self.set_active_task(task_id)

        if not self._ensure_index_ready():
            return None

        if self.compact_global_context is None:
            self.get_compact_global_context()

        if self._should_refine_query_with_llm(task):
            logger.info(
                "ContextManagementAgent(%s) using LLM query refinement for task_id=%s",
                self.id,
                task_id,
            )
            refined_query = self._select_task_query(task)
        else:
            logger.info(
                "ContextManagementAgent(%s) using fallback query for task_id=%s",
                self.id,
                task_id,
            )
            refined_query = self._build_fallback_query(task)
        self.set_query(refined_query)

        self.start_retrieval()
        retrieval = self.index_engine.retrieve(refined_query)

        candidate_summaries = self._summarize_candidates_for_selection(
            retrieval
        )
        selected_ids = self._select_candidate_ids(
            task=task,
            candidate_summaries=candidate_summaries,
        )
        selected_candidates = self._filter_candidates_by_id(
            retrieval,
            selected_ids,
        )

        self.start_assembly()
        assembly = self.index_engine.assemble_from_candidates(
            retrieval_result=retrieval,
            selected_candidates=selected_candidates,
        )

        result = self._json_safe_result({
            "task_id": task_id,
            "task": task,
            "compact_global_context": self.compact_global_context,
            "selected_query": refined_query,
            "retrieval": retrieval,
            "candidate_summaries": candidate_summaries,
            "selected_candidate_ids": selected_ids,
            "selected_candidates": selected_candidates,
            "assembly": assembly,
        })

        self.reset()
        logger.info(
            "ContextManagementAgent(%s) completed build_task_context task_id=%s",
            self.id,
            task_id,
        )
        return result

    def gather_context(self, task_id: str, query: str) -> dict[str, Any] | None:
        self.set_active_task(task_id)
        self.set_query(query)

        try:
            if not self._ensure_index_ready():
                return None

            compact_global_context = self.get_compact_global_context()
            context_result = self.retrieve_context(query)

            if context_result is None:
                return self._json_safe_result({
                    "task_id": task_id,
                    "request": query,
                    "refined_query": query,
                    "compact_global_context": compact_global_context,
                    "retrieval": None,
                    "assembly": None,
                    "source": "context_agent_empty",
                })

            return self._json_safe_result({
                "task_id": task_id,
                "request": query,
                "refined_query": query,
                "compact_global_context": compact_global_context,
                "retrieval": context_result.get("retrieval"),
                "assembly": context_result.get("assembly"),
                "source": "context_agent",
            })
        finally:
            self.reset()