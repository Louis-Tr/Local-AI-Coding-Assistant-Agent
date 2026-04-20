from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Optional, Sequence

from LLM.client import LLMClient
from LLM.data_class import LLMTask
from common.data_class import Agent, AgentStatus, DepartmentType
from project_manager.context_management_agent import ContextManagementAgent
from project_manager.task_decomposition_agent import TaskDecompositionAgent
from project_manager.task_management_agent import TaskManagementAgent

logger = logging.getLogger(__name__)


class ManagerAgentStatus(str, Enum):
    IDLE = "idle"
    ANALYZING_REQUEST = "analyzing_request"
    ORCHESTRATING = "orchestrating"
    WAITING_FOR_INPUT = "waiting_for_input"
    BLOCKED = "blocked"


@dataclass(slots=True, frozen=True)
class ManagerAgentConfig:
    model: str
    system_instruction: str
    analysis_prompt_template: str
    analysis_response_schema: dict[str, Any]
    use_compact_global_context: bool
    enable_workflow_cache: bool
    strict_validation: bool
    allow_fallback: bool

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ManagerAgentConfig":
        model = str(data.get("model", "")).strip()
        if not model:
            raise ValueError("manager config is missing required field 'model'.")

        analysis_prompt_template = str(data.get("analysis_prompt_template", "")).strip()
        if not analysis_prompt_template:
            raise ValueError(
                "manager config is missing required field 'analysis_prompt_template'."
            )

        analysis_response_schema = data.get("analysis_response_schema")
        if (
            not isinstance(analysis_response_schema, dict)
            or not analysis_response_schema
        ):
            raise ValueError(
                "manager config is missing valid 'analysis_response_schema'."
            )

        return cls(
            model=model,
            system_instruction=str(data.get("system_instruction", "")).strip(),
            analysis_prompt_template=analysis_prompt_template,
            analysis_response_schema=dict(analysis_response_schema),
            use_compact_global_context=bool(
                data.get("use_compact_global_context", True)
            ),
            enable_workflow_cache=bool(data.get("enable_workflow_cache", False)),
            strict_validation=bool(data.get("strict_validation", True)),
            allow_fallback=bool(data.get("allow_fallback", False)),
        )


@dataclass(slots=True)
class ManagerAgent(Agent):
    department_type: DepartmentType = DepartmentType.PROJECT_MANAGER
    status: AgentStatus = AgentStatus.IDLE
    role: str = "manager_agent"

    manager_status: ManagerAgentStatus = ManagerAgentStatus.IDLE

    llm_client: LLMClient | None = None
    model_name: str | None = None
    agent_instruction: str = ""
    analysis_prompt_template: str = ""
    analysis_response_schema: dict[str, Any] = field(default_factory=dict)
    use_compact_global_context: bool = True
    enable_workflow_cache: bool = False
    strict_validation: bool = True
    allow_fallback: bool = False

    active_user_request: Optional[str] = None
    active_project_id: Optional[str] = None
    active_workflow_id: Optional[str] = None

    task_decomposition_agents: list[TaskDecompositionAgent] = field(
        default_factory=list
    )
    context_management_agents: list[ContextManagementAgent] = field(
        default_factory=list
    )
    task_management_agents: list[TaskManagementAgent] = field(default_factory=list)

    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def build_from_config(
        cls,
        *,
        config: Mapping[str, Any],
        llm_client: LLMClient | None,
        agent_id: str | None = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> "ManagerAgent":
        parsed_config = ManagerAgentConfig.from_dict(config)
        return cls(
            id=agent_id,
            name="manager_agent",
            llm_client=llm_client,
            model_name=parsed_config.model,
            agent_instruction=parsed_config.system_instruction,
            analysis_prompt_template=parsed_config.analysis_prompt_template,
            analysis_response_schema=parsed_config.analysis_response_schema,
            use_compact_global_context=parsed_config.use_compact_global_context,
            enable_workflow_cache=parsed_config.enable_workflow_cache,
            strict_validation=parsed_config.strict_validation,
            allow_fallback=parsed_config.allow_fallback,
            metadata=metadata or {},
        )

    def execute_request(
        self,
        *,
        request: str,
        extra_context: Optional[Mapping[str, Any]] = None,
    ) -> dict[str, Any]:
        self.active_user_request = request
        self.manager_status = ManagerAgentStatus.ANALYZING_REQUEST
        self.status = AgentStatus.WORKING

        try:
            selected_global_context = self._get_initial_analysis_context(
                request=request,
                extra_context=extra_context,
            )
            analysis_result = self._analyze_request(
                request=request,
                selected_global_context=selected_global_context,
                extra_context=extra_context,
            )
            self._validate_analysis_output(analysis_result)

            optimized_request = (
                str(analysis_result.get("optimized_request", request)).strip()
                or request
            )
            workflow_plan = analysis_result.get("workflow_plan", [])
            if not isinstance(workflow_plan, list):
                workflow_plan = []

            self.manager_status = ManagerAgentStatus.ORCHESTRATING
            workflow_results = self._execute_workflow_plan(
                optimized_request=optimized_request,
                analysis=analysis_result,
                workflow_plan=workflow_plan,
                selected_global_context=selected_global_context,
                extra_context=extra_context,
            )

            return {
                "raw_request": request,
                "selected_global_context": selected_global_context,
                "optimized_request": optimized_request,
                "analysis": analysis_result,
                "workflow_plan": workflow_plan,
                "workflow_results": workflow_results,
                "status": "ok",
                "source": "manager_agent",
            }
        except Exception as exc:  # pragma: no cover
            logger.exception("ManagerAgent(%s) failed request execution", self.id)
            if self.allow_fallback:
                selected_global_context = self._get_initial_analysis_context(
                    request=request,
                    extra_context=extra_context,
                )
                fallback = self._fallback_analysis(request)
                workflow_results = self._execute_workflow_plan(
                    optimized_request=fallback["optimized_request"],
                    analysis=fallback,
                    workflow_plan=fallback["workflow_plan"],
                    selected_global_context=selected_global_context,
                    extra_context=extra_context,
                )
                return {
                    "raw_request": request,
                    "selected_global_context": selected_global_context,
                    "optimized_request": fallback["optimized_request"],
                    "analysis": fallback,
                    "workflow_plan": fallback["workflow_plan"],
                    "workflow_results": workflow_results,
                    "status": "fallback",
                    "source": "manager_agent",
                    "reason": str(exc),
                }

            self.mark_blocked()
            return {
                "raw_request": request,
                "selected_global_context": {},
                "optimized_request": request,
                "analysis": None,
                "workflow_plan": [],
                "workflow_results": [],
                "status": "failed",
                "source": "manager_agent",
                "reason": str(exc),
            }
        finally:
            self.reset()

    def _get_initial_analysis_context(
        self,
        *,
        request: str,
        extra_context: Optional[Mapping[str, Any]],
    ) -> Mapping[str, Any]:
        agent = self._select_available_context_agent()
        if agent is None:
            logger.warning(
                "ManagerAgent(%s) no available context_management_agent for initial analysis context",
                self.id,
            )
            return {}

        task_id = (
            "manager_initial_compact_context"
            if self.use_compact_global_context
            else "manager_initial_global_context"
        )
        query = request
        if extra_context:
            user_constraints = extra_context.get("user_constraints")
            if user_constraints:
                query = f"{request} Constraints: {json.dumps(user_constraints, ensure_ascii=False)}"

        logger.info(
            "ManagerAgent(%s) fetching initial analysis context mode=%s",
            self.id,
            "compact" if self.use_compact_global_context else "global",
        )
        context_result = agent.gather_context(task_id=task_id, query=query)
        if context_result is None:
            logger.warning(
                "ManagerAgent(%s) context_management_agent returned no initial analysis context",
                self.id,
            )
            return {}

        if not isinstance(context_result, Mapping):
            return {"context": context_result}

        if self.use_compact_global_context:
            compact = context_result.get("compact_global_context")
            if isinstance(compact, Mapping):
                return compact

        global_context = context_result.get("global_context")
        if isinstance(global_context, Mapping):
            return global_context

        return context_result

    def _analyze_request(
        self,
        *,
        request: str,
        selected_global_context: Mapping[str, Any],
        extra_context: Optional[Mapping[str, Any]],
    ) -> dict[str, Any]:
        if self.llm_client is None:
            if self.allow_fallback:
                return self._fallback_analysis(request)
            raise ValueError("Manager agent LLM client is not configured.")

        payload = {
            "raw_request": request,
            "selected_global_context": selected_global_context,
            "extra_context": dict(extra_context or {}),
        }

        task = LLMTask(
            name="project_manager.manager.request_analysis",
            system_context=self.agent_instruction,
            task_prompt=self.analysis_prompt_template.format(
                raw_request=json.dumps(request, ensure_ascii=False, indent=2),
                selected_global_context=json.dumps(
                    selected_global_context, ensure_ascii=False, indent=2
                ),
                extra_context=json.dumps(
                    extra_context or {}, ensure_ascii=False, indent=2
                ),
                payload=json.dumps(payload, ensure_ascii=False, indent=2),
            ),
            response_schema=self.analysis_response_schema,
            model=self.model_name,
            metadata={"expect_json": True},
        )

        result = self.llm_client.run_task(task)
        parsed = result.parsed_json or {}
        if not parsed:
            if self.allow_fallback:
                return self._fallback_analysis(request)
            raise ValueError("Manager analysis returned empty JSON output.")
        return parsed

    def _validate_analysis_output(self, analysis: Mapping[str, Any]) -> None:
        if not isinstance(analysis, Mapping):
            raise ValueError("Manager analysis must be a JSON object.")

        required_keys = self.analysis_response_schema.get("required", [])
        if isinstance(required_keys, list):
            for key in required_keys:
                if key not in analysis:
                    raise ValueError(f"Manager analysis missing required key '{key}'.")

        if not self.strict_validation:
            return

        workflow_plan = analysis.get("workflow_plan")
        if not isinstance(workflow_plan, list):
            raise ValueError("Manager analysis field 'workflow_plan' must be an array.")

        seen_step_ids: set[str] = set()
        for index, step in enumerate(workflow_plan, start=1):
            if not isinstance(step, Mapping):
                raise ValueError(
                    f"workflow_plan step at index {index} is not an object."
                )

            step_id = str(step.get("step_id", "")).strip()
            if not step_id:
                raise ValueError(
                    f"workflow_plan step at index {index} is missing 'step_id'."
                )
            if step_id in seen_step_ids:
                raise ValueError(
                    f"workflow_plan contains duplicate step_id '{step_id}'."
                )
            seen_step_ids.add(step_id)

            execution_order = step.get("execution_order")
            if not isinstance(execution_order, int) or execution_order < 1:
                raise ValueError(
                    f"workflow_plan step '{step_id}' has invalid 'execution_order'."
                )

            for required_key in (
                "step_type",
                "assigned_agent",
                "execution_status",
                "depends_on_step_ids",
                "input_reference",
            ):
                if required_key not in step:
                    raise ValueError(
                        f"workflow_plan step '{step_id}' is missing '{required_key}'."
                    )

    def _execute_workflow_plan(
        self,
        *,
        optimized_request: str,
        analysis: Mapping[str, Any],
        workflow_plan: Sequence[Mapping[str, Any]],
        selected_global_context: Mapping[str, Any],
        extra_context: Optional[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        completed_step_ids: set[str] = set()
        shared_state: dict[str, Any] = {
            "raw_request": self.active_user_request,
            "optimized_request": optimized_request,
            "analysis": analysis,
            "selected_global_context": dict(selected_global_context),
            "extra_context": dict(extra_context or {}),
        }

        ordered_steps = sorted(
            (dict(step) for step in workflow_plan),
            key=lambda item: int(item.get("execution_order", 0)),
        )

        for step in ordered_steps:
            step_id = str(step.get("step_id", "")).strip()
            depends_on_step_ids = step.get("depends_on_step_ids") or []
            if any(dep not in completed_step_ids for dep in depends_on_step_ids):
                results.append(
                    {
                        "step_id": step_id,
                        "status": "blocked",
                        "reason": "Dependency steps are not complete.",
                    }
                )
                continue

            step_result = self._execute_workflow_step(
                step=step, shared_state=shared_state
            )
            results.append(step_result)
            if step_result.get("status") == "ok":
                completed_step_ids.add(step_id)
                shared_state[step_id] = step_result.get("result")

        return results

    def _execute_workflow_step(
        self,
        *,
        step: Mapping[str, Any],
        shared_state: dict[str, Any],
    ) -> dict[str, Any]:
        step_id = str(step.get("step_id", "")).strip()
        assigned_agent = str(step.get("assigned_agent", "")).strip()
        input_reference = str(step.get("input_reference", "optimized_request")).strip()
        step_type = str(step.get("step_type", "")).strip()

        step_input = self._resolve_input_reference(
            input_reference=input_reference, shared_state=shared_state
        )
        clean_input = self._normalize_step_input(
            step_type=step_type,
            step_input=step_input,
        )

        if assigned_agent == "manager_agent":
            result = {
                "step_type": step_type,
                "input_reference": input_reference,
                "resolved_input": step_input,
            }
            return {
                "step_id": step_id,
                "assigned_agent": assigned_agent,
                "status": "ok",
                "result": result,
            }

        if assigned_agent == "context_management_agent":
            agent = self._select_available_context_agent()
            if agent is None:
                return self._missing_agent_result(step_id, assigned_agent)
            result = agent.gather_context(task_id=step_id, query=clean_input)
            return {
                "step_id": step_id,
                "assigned_agent": assigned_agent,
                "status": "ok" if result is not None else "failed",
                "result": result,
            }

        if assigned_agent == "task_decomposition_agent":
            agent = self._select_available_decomposition_agent()
            if agent is None:
                return self._missing_agent_result(step_id, assigned_agent)
            result = agent.decompose(
                request=clean_input,
                manager_output=_as_mapping(shared_state.get("analysis", {})).get(
                    "manager_output", shared_state.get("analysis", {})
                ),
                extra_context={
                    "workflow_step": dict(step),
                },
            )
            return {
                "step_id": step_id,
                "assigned_agent": assigned_agent,
                "status": "ok" if result is not None else "failed",
                "result": result,
            }

        if assigned_agent == "task_management_agent":
            agent = self._select_available_task_management_agent()
            if agent is None:
                return self._missing_agent_result(step_id, assigned_agent)

            task_input = step_input
            if isinstance(task_input, Mapping):
                task_id = str(task_input.get("task_id", step_id))
                target_department = task_input.get("target_department")
            else:
                task_id = step_id
                target_department = None

            result = agent.assign_task(
                task_id=task_id, target_department=target_department
            )
            return {
                "step_id": step_id,
                "assigned_agent": assigned_agent,
                "status": "ok" if result is not None else "failed",
                "result": result,
            }

        return {
            "step_id": step_id,
            "assigned_agent": assigned_agent,
            "status": "failed",
            "reason": f"Unsupported assigned_agent '{assigned_agent}'.",
        }

    def _normalize_step_input(self, *, step_type: str, step_input: Any) -> str:
        if isinstance(step_input, str) and step_input.strip():
            return step_input.strip()

        if isinstance(step_input, Mapping):
            for key in (
                "optimized_request",
                "request",
                "raw_request",
                "resolved_input",
            ):
                value = step_input.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()

                if isinstance(value, Mapping):
                    nested = self._normalize_step_input(
                        step_type=step_type,
                        step_input=value,
                    )
                    if nested:
                        return nested

        fallback = str(step_input).strip()
        return fallback[:500]

    def _resolve_input_reference(
        self, *, input_reference: str, shared_state: Mapping[str, Any]
    ) -> Any:
        if not input_reference.strip():
            return shared_state.get("optimized_request")

        if input_reference in shared_state:
            return shared_state[input_reference]

        path_parts = [part for part in input_reference.split(".") if part]
        current: Any = shared_state
        for part in path_parts:
            if isinstance(current, Mapping) and part in current:
                current = current[part]
            else:
                return shared_state.get("optimized_request")
        return current

    def _fallback_analysis(self, request: str) -> dict[str, Any]:
        return {
            "optimized_request": request,
            "manager_output": {
                "request_summary": request,
                "classification": {
                    "level": "unit",
                    "complexity_score": 0.3,
                    "confidence": 0.4,
                },
                "scope": {
                    "change_scope": "single_file",
                    "primary_domain": "shared",
                    "architectural_impact": "none",
                },
                "target": {
                    "type": "module",
                    "name": "unknown",
                },
                "missing_context": {
                    "is_blocked": False,
                    "items": [],
                },
                "decision": {
                    "decomposition_target_level": "unit",
                },
            },
            "workflow_plan": [
                {
                    "step_id": "workflow_step_1",
                    "execution_order": 1,
                    "step_type": "decompose",
                    "assigned_agent": "task_decomposition_agent",
                    "execution_status": "pending",
                    "depends_on_step_ids": [],
                    "input_reference": "optimized_request",
                }
            ],
        }

    def _missing_agent_result(
        self, step_id: str, assigned_agent: str
    ) -> dict[str, Any]:
        return {
            "step_id": step_id,
            "assigned_agent": assigned_agent,
            "status": "failed",
            "reason": f"No available {assigned_agent}.",
        }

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

    def wait_for_input(self) -> None:
        self.manager_status = ManagerAgentStatus.WAITING_FOR_INPUT
        self.status = AgentStatus.WAITING

    def mark_blocked(self) -> None:
        self.manager_status = ManagerAgentStatus.BLOCKED
        self.status = AgentStatus.BLOCKED

    def reset(self) -> None:
        self.manager_status = ManagerAgentStatus.IDLE
        self.status = AgentStatus.IDLE
        self.assigned_task_id = None
        self.active_user_request = None


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}
