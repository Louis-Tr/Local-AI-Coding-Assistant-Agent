from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Mapping
from uuid import uuid4

from .atomic_dependency_planner import AtomicDependencyPlanner
from .coding_agent import CodingAgent
from .config import ProjectConfig
from .context_management_agent import ContextManagementAgent
from .contracts import (
    AppLayer,
    BlockedTask,
    CodingTaskResult,
    ContextPackage,
    ExecutionReadyTask,
    FinalWorkflowResult,
    NEXT_LOWER_TASK_LEVEL,
    Operation,
    RequestAnalysisResult,
    RequestRecord,
    RouteDecision,
    TargetRef,
    TargetType,
    TaskLevel,
    TaskNode,
    TaskReadinessReview,
    TaskStatus, AtomicDependencyPlan,
)
from .llm_utils import build_default_llm_client, run_llm_json
from .task_decomposition_agent import TaskDecompositionAgent
from .task_management_agent import TaskManagementAgent


_BROAD_ATOMIC_PHRASES = (
    "implement feature",
    "build feature",
    "fix system",
    "add full support",
    "refactor app",
    "make it work",
    "handle everything",
    "end to end",
    "full stack",
)


@dataclass(slots=True)
class ManagerAgent:
    """
    Orchestrates the deterministic web/app manager workflow.

    Boundary:
    - Manager owns workflow order only.
    - LLM proposes request analysis/decomposition.
    - Deterministic router decides flow.
    - CodingAgent only receives atomic_change tasks.
    """

    llm_client: Any
    config: Any
    context_agent: ContextManagementAgent
    decomposition_agent: TaskDecompositionAgent
    task_management_agent: TaskManagementAgent
    atomic_dependency_planner: AtomicDependencyPlanner
    coding_agent: CodingAgent
    max_decomposition_depth: int = 3
    max_total_tasks: int = 50
    max_atomic_tasks: int = 25

    @classmethod
    def build(
        cls,
        *,
        project_config: ProjectConfig,
        context_agent: ContextManagementAgent,
        decomposition_agent: TaskDecompositionAgent,
        task_management_agent: TaskManagementAgent,
        atomic_dependency_planner: AtomicDependencyPlanner,
        coding_agent: CodingAgent,
        llm_client: Any | None = None,
    ) -> "ManagerAgent":
        if llm_client is None:
            llm_client = build_default_llm_client(
                api_key=project_config.openai_api_key,
                default_model=project_config.manager_agent.model,
            )
        return cls(
            llm_client=llm_client,
            config=project_config.manager_agent,
            context_agent=context_agent,
            decomposition_agent=decomposition_agent,
            task_management_agent=task_management_agent,
            coding_agent=coding_agent,
            atomic_dependency_planner=atomic_dependency_planner,
        )

    def execute_request(
        self,
        *,
        raw_user_request: str,
        extra_context: Mapping[str, Any] | None = None,
        generate_code: bool = True,
    ) -> FinalWorkflowResult:
        request = RequestRecord(
            request_id=self._new_id("req"),
            raw_user_request=raw_user_request,
            root_task_level=TaskLevel.REQUEST,
            extra_context=dict(extra_context or {}),
            created_at=datetime.now(UTC).isoformat(),
        )
        workflow_id = self._new_id("wf")

        context_used: list[ContextPackage] = []
        readiness_reviews: list[TaskReadinessReview] = []
        tree: list[TaskNode] = []
        final_tasks: list[ExecutionReadyTask] = []
        pending_atomic_tasks: list[ExecutionReadyTask] = []
        context_by_task_id: dict[str, ContextPackage] = {}
        task_by_id: dict[str, ExecutionReadyTask] = {}

        blocked: list[BlockedTask] = []
        generated: list[CodingTaskResult] = []
        generated_by_task_id: dict[str, CodingTaskResult] = {}
        confidence_notes: list[str] = []
        assumptions: list[str] = []


        global_context = self.context_agent.gather_global_context(raw_user_request=raw_user_request)
        context_used.append(global_context)

        analysis = self._analyze_request(
            request_record=request,
            global_context=global_context,
        )
        assumptions.extend(analysis.assumptions)
        if analysis.confidence < 0.65:
            confidence_notes.append(f"Low request analysis confidence: {analysis.confidence:.2f}")
        if analysis.missing_information:
            confidence_notes.append("Proceeding with assumptions despite missing information: " + "; ".join(analysis.missing_information))

        root = self._root_task_from_analysis(request, analysis)
        tree.append(root)
        queue: list[TaskNode] = [root]
        processed = 0

        while queue and processed < self.max_total_tasks and len(pending_atomic_tasks) < self.max_atomic_tasks:
            task = queue.pop(0)
            processed += 1

            decision, reason = self._route_task(task)
            review = self._review_from_decision(task, decision, reason)
            readiness_reviews.append(review)

            if decision == RouteDecision.BLOCK:
                blocked.append(self._blocked(task, reason, review.missing_requirements))
                tree = _replace_task(
                    tree,
                    task.model_copy(update={"status": TaskStatus.BLOCKED}),
                )
                continue

            context = self.context_agent.gather_context_for_task(
                task=task,
                context_goal=(
                    "decompose one level lower" if decision == RouteDecision.DECOMPOSE else "generate code for one atomic web/app change"
                ),
            )

            context_used.append(context)

            if not context.sufficient:
                if decision == RouteDecision.EXECUTE:
                    if not self._can_execute_with_weak_context(task, context):
                        blocked.append(
                            self._blocked(
                                task,
                                "Context was insufficient for atomic execution.",
                                context.missing_context,
                            )
                        )
                        tree = _replace_task(
                            tree,
                            task.model_copy(update={"status": TaskStatus.BLOCKED}),
                        )
                        continue

                    confidence_notes.append(
                        f"Executing CREATE atomic task with weak context because target file is new: "
                        f"{task.task_id}"
                    )

                    context = context.model_copy(
                        update={
                            "sufficient": True,
                            "missing_context": [],
                            "confidence": max(context.confidence, 0.65),
                        }
                    )

                else:
                    confidence_notes.append(
                        f"Proceeding with decomposition despite weak context for "
                        f"{task.task_level.value} task {task.task_id}: "
                        f"{'; '.join(context.missing_context[:3])}"
                    )

            if decision == RouteDecision.DECOMPOSE:
                if task.depth >= self.max_decomposition_depth:
                    blocked.append(self._blocked(task, "Maximum decomposition depth reached.", []))
                    tree = _replace_task(tree, task.model_copy(update={"status": TaskStatus.BLOCKED}))
                    continue

                try:
                    decomposition = self.decomposition_agent.decompose_one_level(
                        parent_task=task,
                        context_package=context,
                        readiness_review=review,
                    )
                except Exception as exc:
                    blocked.append(self._blocked(task, f"Decomposition failed: {exc}", []))
                    tree = _replace_task(tree, task.model_copy(update={"status": TaskStatus.BLOCKED}))
                    continue

                tree = _replace_task(
                    tree,
                    task.model_copy(update={"status": TaskStatus.NEEDS_DECOMPOSITION}),
                )

                children = self._child_nodes(
                    parent=task,
                    child_drafts=decomposition.child_tasks,
                )

                children = self._dedupe_task_nodes(children)

                children, child_errors = self._validate_decomposition_children(
                    parent=task,
                    children=children,
                )

                if child_errors:
                    blocked.append(
                        self._blocked(
                            task,
                            "Invalid decomposition output.",
                            child_errors,
                        )
                    )
                    tree = _replace_task(
                        tree,
                        task.model_copy(update={"status": TaskStatus.BLOCKED}),
                    )
                    continue

                for child in reversed(children):
                    tree.append(child)
                    queue.insert(0, child)

                continue

            if decision == RouteDecision.EXECUTE:
                atomic_ok, atomic_reason, missing = self._validate_atomic_task(task)
                if not atomic_ok:
                    blocked.append(self._blocked(task, atomic_reason, missing))
                    tree = _replace_task(
                        tree,
                        task.model_copy(update={"status": TaskStatus.BLOCKED}),
                    )
                    continue

                ready = self._execution_ready(task, context)

                pending_atomic_tasks.append(ready)
                context_by_task_id[ready.task_id] = context
                task_by_id[ready.task_id] = ready

                tree = _replace_task(
                    tree,
                    task.model_copy(update={"status": TaskStatus.CONTEXT_READY}),
                )
                continue

        if queue:
            confidence_notes.append("Stopped because max_total_tasks or max_atomic_tasks was reached.")

        pending_atomic_tasks = self._dedupe_final_tasks(pending_atomic_tasks)

        if not pending_atomic_tasks:
            task_management_result = self.task_management_agent.accept_atomic_tasks(
                workflow_id=workflow_id,
                tasks=[],
            )

            return FinalWorkflowResult(
                request_id=request.request_id,
                workflow_id=workflow_id,
                original_request=request.raw_user_request,
                root_task_level=root.task_level,
                optimized_request=analysis.optimized_request,
                decomposition_tree=tree,
                final_atomic_tasks=[],
                blocked_tasks=blocked,
                context_used=context_used,
                readiness_reviews=readiness_reviews,
                task_management_result=task_management_result,
                generated_code_results=generated,
                assumptions=assumptions,
                confidence_notes=confidence_notes,
                status="blocked" if blocked else "completed",
            )

        dependency_plan = self.atomic_dependency_planner.plan(
            atomic_tasks=pending_atomic_tasks,
            context_by_task_id=context_by_task_id,
        )

        ordered_tasks = [
            task_by_id[task_id]
            for task_id in dependency_plan.ordered_task_ids
            if task_id in task_by_id
        ]

        blocked_reason_map = {
            item.task_id: item.reason
            for item in dependency_plan.blocked_reasons
        }

        for ready in ordered_tasks:
            if ready.task_id in dependency_plan.blocked_task_ids:
                blocked.append(
                    self._blocked_execution_ready(
                        ready,
                        blocked_reason_map.get(
                            ready.task_id,
                            "Blocked by dependency planner.",
                        ),
                        [],
                    )
                )
                continue

            context = context_by_task_id[ready.task_id]

            context = self._with_dependency_generated_context(
                context=context,
                task_id=ready.task_id,
                dependency_plan=dependency_plan,
                generated_by_task_id=generated_by_task_id,
            )

            if generate_code:
                coding_result = self.coding_agent.generate_code(
                    task=ready,
                    context_package=context,
                )
                generated.append(coding_result)

                if coding_result.status != "generated":
                    blocked.append(
                        self._blocked_execution_ready(
                            ready,
                            coding_result.summary or "CodingAgent blocked code generation.",
                            coding_result.notes + coding_result.verification_steps,
                        )
                    )
                    continue

                generated_by_task_id[ready.task_id] = coding_result

            final_tasks.append(ready)
            tree = [
                node.model_copy(update={"status": TaskStatus.EXECUTION_READY})
                if node.task_id == ready.task_id
                else node
                for node in tree
            ]

        final_tasks = self._dedupe_final_tasks(final_tasks)

        task_management_result = self.task_management_agent.accept_atomic_tasks(
            workflow_id=workflow_id,
            tasks=final_tasks,
        )

        status = (
            "completed" if final_tasks and not blocked else
            "blocked" if blocked and not final_tasks else
            "partial"
        )

        return FinalWorkflowResult(
            request_id=request.request_id,
            workflow_id=workflow_id,
            original_request=request.raw_user_request,
            root_task_level=root.task_level,
            optimized_request=analysis.optimized_request,
            decomposition_tree=tree,
            final_atomic_tasks=final_tasks,
            blocked_tasks=blocked,
            context_used=context_used,
            readiness_reviews=readiness_reviews,
            task_management_result=task_management_result,
            generated_code_results=generated,
            assumptions=assumptions,
            confidence_notes=confidence_notes,
            status=status,
        )

    def _analyze_request(
        self,
        *,
        request_record: RequestRecord,
        global_context: ContextPackage,
    ) -> RequestAnalysisResult:
        prompt = f"""
You are the ManagerAgent request analyzer for a deterministic web/app coding workflow.

Raw user request:
{request_record.raw_user_request}

Extra context:
{json.dumps(request_record.extra_context, ensure_ascii=False, indent=2)}

Global project context:
{global_context.assembled_context[:22000]}

Return JSON only.

Goal:
- Normalize the request.
- Infer the starting task_level without asking the user for scope.
- Identify affected web/app layers, target types, operations, and initial target.

Deterministic defaults:
- If the request is broad/user-visible, infer feature.
- If it is one technical area, infer change_set.
- If it clearly names one file/symbol/route/schema/table and one operation, infer atomic_change.
- If frontend is not mentioned, do not assume frontend UI work.
- For data persistence API features, backend + database + test are likely affected.
- LLM proposes fields; router/validator will decide execution.
"""
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager.manager.analyze_request.webapp",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=RequestAnalysisResult.strict_json_schema(),
        )
        return RequestAnalysisResult.model_validate(parsed)

    def _root_task_from_analysis(self, request: RequestRecord, analysis: RequestAnalysisResult) -> TaskNode:
        layer = analysis.affected_layers[0] if analysis.affected_layers else analysis.initial_target.layer
        target_type = analysis.affected_target_types[0] if analysis.affected_target_types else analysis.initial_target.target_type
        operation = analysis.likely_operations[0] if analysis.likely_operations else analysis.initial_target.operation
        target = analysis.initial_target.model_copy(update={
            "layer": layer,
            "target_type": target_type,
            "operation": operation,
        })
        return TaskNode(
            task_id=self._new_id("task"),
            task_level=analysis.inferred_task_level,
            layer=layer,
            target_type=target_type,
            operation=operation,
            task_description=request.raw_user_request,
            optimized_description=analysis.optimized_request,
            target=target,
            expected_output=analysis.expected_outcome,
            dependencies=[],
            input_contracts=[],
            output_contracts=[],
            files_to_edit=[analysis.initial_target.path] if analysis.initial_target.path and operation != Operation.CREATE else [],
            files_to_create=[analysis.initial_target.path] if analysis.initial_target.path and operation == Operation.CREATE else [],
            completion_checks=[],
            depth=0,
        )

    def _route_task(self, task: TaskNode) -> tuple[RouteDecision, str]:
        if task.task_level == TaskLevel.ATOMIC_CHANGE:
            return RouteDecision.EXECUTE, "Atomic task must be validated after context retrieval."

        next_level = NEXT_LOWER_TASK_LEVEL.get(task.task_level.value)
        if next_level is not None:
            return RouteDecision.DECOMPOSE, (
                f"{task.task_level.value} must decompose to {next_level}."
            )

        return RouteDecision.BLOCK, "Unknown task level routing state."

    def _validate_atomic_task(self, task: TaskNode) -> tuple[bool, str, list[str]]:
        missing: list[str] = []

        if task.task_level != TaskLevel.ATOMIC_CHANGE:
            missing.append("task_level must be atomic_change")

        if task.layer == AppLayer.UNKNOWN:
            missing.append("layer is unknown")

        if task.operation == Operation.NONE:
            missing.append("operation is none")

        if not task.files_to_edit and not task.files_to_create and not task.target.path:
            missing.append("target path or file operation path is missing")

        if task.operation == Operation.CREATE and not task.files_to_create and not task.target.path:
            missing.append("create operation requires files_to_create or target.path")

        if task.operation in {Operation.MODIFY, Operation.REGISTER, Operation.TEST}:
            if not task.files_to_edit and not task.target.path:
                missing.append(f"{task.operation.value} operation requires files_to_edit or target.path")

        if not task.completion_checks:
            missing.append("completion_checks are missing")

        text = task.effective_instruction.lower()
        has_precise_target = bool(
            task.target.path
            or task.files_to_edit
            or task.files_to_create
        )

        has_precise_symbol = bool(
            task.target.symbol
            or task.target.route_path
            or task.target.schema_name
            or task.target.table_name
        )

        if not has_precise_target and any(phrase in text for phrase in _BROAD_ATOMIC_PHRASES):
            missing.append("instruction is too broad for atomic execution")

        if not has_precise_symbol and any(phrase in text for phrase in _BROAD_ATOMIC_PHRASES):
            missing.append("instruction is too broad for atomic execution")

        if missing:
            return False, "Atomic task is not execution-ready.", missing

        return True, "Atomic task is execution-ready.", []

    def _validate_decomposition_children(
            self,
            *,
            parent: TaskNode,
            children: list[TaskNode],
    ) -> tuple[list[TaskNode], list[str]]:
        errors: list[str] = []

        expected = NEXT_LOWER_TASK_LEVEL.get(parent.task_level.value)
        if expected is None:
            return [], [f"{parent.task_level.value} cannot be decomposed."]

        if not children:
            return [], ["Decomposition returned no child tasks."]

        valid: list[TaskNode] = []
        seen: set[tuple[str, str, str, str | None, str | None, str | None, str | None]] = set()

        for child in children:
            if child.task_level.value != expected:
                errors.append(
                    f"Child {child.task_id} has invalid level {child.task_level.value}; expected {expected}."
                )
                continue

            if child.task_description.strip().lower() == parent.effective_instruction.strip().lower():
                errors.append(f"Child {child.task_id} repeats parent instruction.")
                continue

            if child.depth != parent.depth + 1:
                child = child.model_copy(update={"depth": parent.depth + 1})

            if child.layer == AppLayer.UNKNOWN and parent.layer != AppLayer.UNKNOWN:
                child = child.model_copy(update={"layer": parent.layer})

            if child.operation == Operation.NONE and parent.operation != Operation.NONE:
                child = child.model_copy(update={"operation": parent.operation})

            key = (
                child.task_level.value,
                child.layer.value,
                child.target_type.value,
                child.target.path,
                child.target.symbol,
                child.target.route_method,
                child.target.route_path,
            )

            if key in seen:
                continue

            seen.add(key)
            valid.append(child)

        if not valid:
            errors.append("All decomposition children were invalid or duplicate.")

        return valid, errors

    def _dependency_chain(
            self,
            *,
            task_id: str,
            dependency_plan: AtomicDependencyPlan,
    ) -> set[str]:
        dependency_map = {
            dep.task_id: set(dep.depends_on_task_ids)
            for dep in dependency_plan.dependencies
        }

        result: set[str] = set()
        stack = list(dependency_map.get(task_id, set()))

        while stack:
            current = stack.pop()
            if current in result:
                continue
            result.add(current)
            stack.extend(dependency_map.get(current, set()))

        return result

    def _with_dependency_generated_context(
            self,
            *,
            context: ContextPackage,
            task_id: str,
            dependency_plan: AtomicDependencyPlan,
            generated_by_task_id: dict[str, CodingTaskResult],
    ) -> ContextPackage:
        dependency_ids = self._dependency_chain(
            task_id=task_id,
            dependency_plan=dependency_plan,
        )

        relevant_results = [
            generated_by_task_id[dep_id].to_payload()
            for dep_id in dependency_ids
            if dep_id in generated_by_task_id
               and generated_by_task_id[dep_id].status == "generated"
        ]

        if not relevant_results:
            return context

        return context.model_copy(
            update={
                "assembled_context": (
                        context.assembled_context
                        + "\n\n## Generated Dependency Context\n"
                        + json.dumps(relevant_results, indent=2, ensure_ascii=False)
                )
            }
        )

    def _review_from_decision(self, task: TaskNode, decision: RouteDecision, reason: str) -> TaskReadinessReview:
        is_ready = decision == RouteDecision.EXECUTE
        needs_decomp = decision == RouteDecision.DECOMPOSE
        next_level = NEXT_LOWER_TASK_LEVEL[task.task_level.value]
        return TaskReadinessReview(
            task_id=task.task_id,
            is_execution_ready=is_ready,
            needs_decomposition=needs_decomp,
            blocked=decision == RouteDecision.BLOCK,
            confidence=1.0,
            recommended_next_task_level=TaskLevel(next_level) if next_level else None,
            missing_requirements=[] if decision != RouteDecision.BLOCK else [reason],
            reasoning_summary=reason,
        )

    def _child_nodes(self, *, parent: TaskNode, child_drafts: list[Any]) -> list[TaskNode]:
        children: list[TaskNode] = []
        for child in child_drafts:
            target = child.target
            if target.layer == AppLayer.UNKNOWN:
                target = target.model_copy(update={"layer": child.layer})
            if target.target_type != child.target_type:
                target = target.model_copy(update={"target_type": child.target_type})
            if target.operation == Operation.NONE:
                target = target.model_copy(update={"operation": child.operation})
            children.append(TaskNode(
                task_id=self._new_id("task"),
                parent_task_id=parent.task_id,
                task_level=child.task_level,
                layer=child.layer,
                target_type=child.target_type,
                operation=child.operation,
                task_description=child.task_description,
                optimized_description=child.task_description,
                target=target,
                expected_output=child.expected_output,
                dependencies=child.dependencies,
                input_contracts=child.input_contracts,
                output_contracts=child.output_contracts,
                files_to_edit=child.files_to_edit,
                files_to_create=child.files_to_create,
                completion_checks=child.completion_checks,
                depth=parent.depth + 1,
            ))
        return children

    def _execution_ready(self, task: TaskNode, context: ContextPackage) -> ExecutionReadyTask:
        return ExecutionReadyTask(
            task_id=task.task_id,
            instruction=task.effective_instruction,
            layer=task.layer,
            target_type=task.target_type,
            operation=task.operation,
            target=task.target,
            expected_output=task.expected_output,
            dependencies=task.dependencies,
            input_contracts=task.input_contracts,
            output_contracts=task.output_contracts,
            context_id=context.context_id,
            files_to_edit=task.files_to_edit or ([task.target.path] if task.target.path and task.operation != Operation.CREATE else []),
            files_to_create=task.files_to_create or ([task.target.path] if task.target.path and task.operation == Operation.CREATE else []),
            completion_checks=task.completion_checks,
        )

    def _blocked(self, task: TaskNode, reason: str, missing: list[str]) -> BlockedTask:
        return BlockedTask(
            task_id=task.task_id,
            task_level=task.task_level,
            layer=task.layer,
            target_type=task.target_type,
            operation=task.operation,
            instruction=task.effective_instruction,
            reason=reason,
            missing_context=missing,
        )

    def _blocked_execution_ready(
            self,
            task: ExecutionReadyTask,
            reason: str,
            missing: list[str],
    ) -> BlockedTask:
        return BlockedTask(
            task_id=task.task_id,
            task_level=TaskLevel.ATOMIC_CHANGE,
            layer=task.layer,
            target_type=task.target_type,
            operation=task.operation,
            instruction=task.instruction,
            reason=reason,
            missing_context=missing,
        )

    def _with_staged_code(
            self,
            context: ContextPackage,
            staged_code_results: list[CodingTaskResult],
    ) -> ContextPackage:
        return context.model_copy(update={
            "assembled_context": (
                    context.assembled_context
                    + "\n\n## Staged Generated Code Changes\n"
                    + json.dumps(
                [result.to_payload() for result in staged_code_results],
                indent=2,
                ensure_ascii=False,
            )
            ),
            "confidence": max(context.confidence, 0.70),
        })

    def _can_execute_with_weak_context(
            self,
            task: TaskNode,
            context: ContextPackage,
    ) -> bool:
        if task.operation != Operation.CREATE:
            return False

        if task.task_level != TaskLevel.ATOMIC_CHANGE:
            return False

        if task.layer == AppLayer.UNKNOWN:
            return False

        if not task.files_to_create and not task.target.path:
            return False

        if not task.completion_checks:
            return False

        if not context.context_items:
            return False

        return True

    def _dedupe_final_tasks(self, tasks: list[ExecutionReadyTask]) -> list[ExecutionReadyTask]:
        seen: set[tuple[str, str, str, str | None, str | None, str | None, str | None, str]] = set()
        deduped: list[ExecutionReadyTask] = []
        for task in tasks:
            key = (
                task.layer.value,
                task.target_type.value,
                task.operation.value,
                task.target.path,
                task.target.symbol,
                task.target.route_method,
                task.target.route_path,
                task.instruction.lower().strip(),
            )
            if key in seen:
                continue
            seen.add(key)
            deduped.append(task)
        return deduped

    def _dedupe_task_nodes(self, tasks: list[TaskNode]) -> list[TaskNode]:
        seen: set[tuple[str, str, str, str | None, str | None, str | None, str | None, str]] = set()
        out: list[TaskNode] = []
        for task in tasks:
            key = (
                task.task_level.value,
                task.layer.value,
                task.target_type.value,
                task.target.path,
                task.target.symbol,
                task.target.route_method,
                task.target.route_path,
                task.effective_instruction.lower().strip(),
            )
            if key in seen:
                continue
            seen.add(key)
            out.append(task)
        return out

    def _new_id(self, prefix: str) -> str:
        return f"{prefix}_{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}_{uuid4().hex[:8]}"


def _replace_task(tasks: list[TaskNode], updated: TaskNode) -> list[TaskNode]:
    return [updated if task.task_id == updated.task_id else task for task in tasks]
