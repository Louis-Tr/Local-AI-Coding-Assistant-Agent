from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Mapping
from uuid import uuid4

from .context_management_agent import ContextManagementAgent
from .contracts import (
    BlockedTask,
    ContextPackage,
    ExecutionReadyTask,
    FinalWorkflowResult,
    NEXT_LOWER_SCOPE,
    RequestOptimizationResult,
    RequestRecord,
    ScopeLevel,
    TaskNode,
    TaskStatus,
    UnitTaskCheckResult,
)
from .llm_utils import run_llm_json
from .task_decomposition_agent import TaskDecompositionAgent
from .unit_task_rules import UnitTaskRuleEngine

logger = logging.getLogger(__name__)


@dataclass(slots=True, frozen=True)
class ManagerAgentConfig:
    model: str
    system_instruction: str = ""
    max_decomposition_depth: int = 8
    max_total_tasks: int = 64


@dataclass(slots=True)
class ManagerAgent:
    """
    Boundary:
    - Owns orchestration.
    - Does not infer or upgrade user-selected scope.
    - Does not query index directly.
    - Does not decompose tasks itself.
    """

    llm_client: Any
    config: ManagerAgentConfig
    context_agent: ContextManagementAgent
    decomposition_agent: TaskDecompositionAgent
    unit_rule_engine: UnitTaskRuleEngine = field(default_factory=UnitTaskRuleEngine)

    def execute_request(
        self,
        *,
        raw_user_request: str,
        user_selected_scope: ScopeLevel | str,
        extra_context: Mapping[str, Any] | None = None,
    ) -> FinalWorkflowResult:
        scope = (
            user_selected_scope
            if isinstance(user_selected_scope, ScopeLevel)
            else ScopeLevel(str(user_selected_scope))
        )
        request_id = self._new_id("req")
        request_record = RequestRecord(
            request_id=request_id,
            raw_user_request=raw_user_request,
            user_selected_scope=scope,
            extra_context=dict(extra_context or {}),
            created_at=datetime.now(UTC).isoformat(),
        )

        root = TaskNode(
            task_id=self._new_id("task"),
            parent_task_id=None,
            scope=scope,
            task_description=raw_user_request,
            depth=0,
        )

        queue: list[TaskNode] = [root]
        all_nodes: list[TaskNode] = []
        contexts: list[ContextPackage] = []
        checks: list[UnitTaskCheckResult] = []
        final_tasks: list[ExecutionReadyTask] = []
        blocked_tasks: list[BlockedTask] = []
        confidence_notes: list[str] = []
        root_optimized = ""

        while queue:
            if len(all_nodes) + len(queue) > self.config.max_total_tasks:
                blocked_tasks.append(
                    BlockedTask(
                        task_id="workflow",
                        scope=scope,
                        instruction=raw_user_request,
                        reason="Max total task guard reached.",
                    )
                )
                break

            task = queue.pop(0)
            all_nodes.append(task)

            context = self.context_agent.gather_context_for_task(
                task_id=task.task_id,
                task_description=task.optimized_description or task.task_description,
                scope=task.scope,
            )
            contexts.append(context)
            confidence_notes.append(
                f"{task.task_id}: context confidence={context.confidence:.2f}, sufficient={context.sufficient}"
            )

            optimized = self._optimize_task(
                task=task,
                request_record=request_record,
                context_package=context,
            )
            if task.parent_task_id is None:
                root_optimized = optimized.optimized_request

            task = task.model_copy(
                update={
                    "optimized_description": optimized.optimized_request,
                    "target": optimized.target,
                    "expected_output": optimized.expected_outcome,
                    "status": TaskStatus.CONTEXT_READY,
                }
            )
            all_nodes[-1] = task

            if context.outside_scope_context_required:
                blocked_tasks.append(
                    BlockedTask(
                        task_id=task.task_id,
                        scope=task.scope,
                        instruction=task.optimized_description or task.task_description,
                        reason="Context Agent reported required context outside fixed user-selected scope.",
                        missing_context=context.missing_context,
                    )
                )
                continue

            unit_check = self.unit_rule_engine.check(task=task, context_package=context)
            checks.append(unit_check)

            if unit_check.is_unit_task:
                final_tasks.append(
                    ExecutionReadyTask(
                        task_id=task.task_id,
                        instruction=task.optimized_description or task.task_description,
                        target=task.target,
                        expected_output=task.expected_output,
                        dependencies=task.dependencies,
                        context_task_id=context.task_id,
                    )
                )
                all_nodes[-1] = task.model_copy(
                    update={"status": TaskStatus.UNIT_READY}
                )
                continue

            if unit_check.blocked or NEXT_LOWER_SCOPE[task.scope.value] is None:
                blocked_tasks.append(
                    BlockedTask(
                        task_id=task.task_id,
                        scope=task.scope,
                        instruction=task.optimized_description or task.task_description,
                        reason=unit_check.reason,
                        missing_context=context.missing_context,
                    )
                )
                all_nodes[-1] = task.model_copy(update={"status": TaskStatus.BLOCKED})
                continue

            if task.depth >= self.config.max_decomposition_depth:
                blocked_tasks.append(
                    BlockedTask(
                        task_id=task.task_id,
                        scope=task.scope,
                        instruction=task.optimized_description or task.task_description,
                        reason="Max decomposition depth reached.",
                    )
                )
                all_nodes[-1] = task.model_copy(update={"status": TaskStatus.BLOCKED})
                continue

            decomposition = self.decomposition_agent.decompose_one_level(
                parent_task=task,
                context_package=context,
                unit_check=unit_check,
            )

            child_nodes = [
                TaskNode(
                    task_id=self._new_id("task"),
                    parent_task_id=task.task_id,
                    scope=child.scope,
                    task_description=child.task_description,
                    target=child.target,
                    expected_output=child.expected_output,
                    dependencies=child.dependencies,
                    depth=task.depth + 1,
                )
                for child in decomposition.child_tasks
            ]
            queue.extend(child_nodes)
            all_nodes[-1] = task.model_copy(
                update={"status": TaskStatus.NEEDS_DECOMPOSITION}
            )

        status = (
            "ok"
            if final_tasks and not blocked_tasks
            else ("blocked" if blocked_tasks and not final_tasks else "partial")
        )
        return FinalWorkflowResult(
            request_id=request_id,
            original_request=raw_user_request,
            user_selected_scope=scope,
            optimized_request=root_optimized or raw_user_request,
            decomposition_tree=all_nodes,
            final_unit_tasks=final_tasks,
            blocked_tasks=blocked_tasks,
            context_used=contexts,
            unit_task_rule_results=checks,
            confidence_notes=confidence_notes,
            status=status,
        )

    def _optimize_task(
        self,
        *,
        task: TaskNode,
        request_record: RequestRecord,
        context_package: ContextPackage,
    ) -> RequestOptimizationResult:
        prompt = f"""
            You are the ManagerAgent request optimizer.
            
            Original request:
            {request_record.raw_user_request}
            
            Current task:
            {json.dumps(task.to_payload(), ensure_ascii=False, indent=2)}
            
            Fixed user-selected/root scope:
            {request_record.user_selected_scope}
            
            Current task scope:
            {task.scope}
            
            Extra context:
            {json.dumps(request_record.extra_context, ensure_ascii=False, indent=2)}
            
            Context package:
            {context_package.assembled_context[:16000]}
            
            Return JSON only.
            
            Hard rules:
            - Do not infer a new scope.
            - Do not upgrade scope.
            - Do not decompose the task.
            - Only rewrite the task to be precise, project-aligned, and measurable.
            - Echo user_selected_scope exactly as: {request_record.user_selected_scope}
            """
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager_scoped.manager.optimize_task",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=RequestOptimizationResult.strict_json_schema(),
        )

        # Hard guardrail: preserve root selected scope in optimizer output.
        parsed["user_selected_scope"] = request_record.user_selected_scope
        return RequestOptimizationResult.model_validate(parsed)

    def _new_id(self, prefix: str) -> str:
        return (
            f"{prefix}_{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}_{uuid4().hex[:8]}"
        )
