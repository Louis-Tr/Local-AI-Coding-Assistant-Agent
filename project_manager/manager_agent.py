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
    AtomicDependencyPlan,
    BlockedTask,
    CodingTaskResult,
    ContextPackage,
    DecompositionResult,
    ExecutionReadyTask,
    FinalWorkflowResult,
    Operation,
    RequestAnalysisResult,
    RequestRecord,
    RouteDecision,
    TargetType,
    TaskLevel,
    TaskNode,
    TaskReadinessReview,
    TaskStatus,
)
from .llm_utils import build_default_llm_client, run_llm_json
from .task_decomposition_agent import TaskDecompositionAgent
from .task_management_agent import TaskManagementAgent

_BROAD_UNIT_PHRASES = (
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
    New workflow:
        system  -> feature tasks
        feature -> unit tasks
        unit    -> CodingAgent

    Manager owns orchestration/routing only.
    Decomposition outputs local dependency ids; Manager resolves them to runtime task_ids.
    """

    llm_client: Any
    config: Any
    context_agent: ContextManagementAgent
    decomposition_agent: TaskDecompositionAgent
    task_management_agent: TaskManagementAgent
    atomic_dependency_planner: AtomicDependencyPlanner
    coding_agent: CodingAgent
    max_decomposition_depth: int = 2
    max_total_tasks: int = 50
    max_unit_tasks: int = 25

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
                default_model=project_config.context_agent.model,
                provider=project_config.default_llm_provider,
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
            root_task_level=TaskLevel.SYSTEM,
            extra_context=dict(extra_context or {}),
            created_at=datetime.now(UTC).isoformat(),
        )
        workflow_id = self._new_id("wf")

        context_used: list[ContextPackage] = []
        readiness_reviews: list[TaskReadinessReview] = []
        tree: list[TaskNode] = []
        final_tasks: list[ExecutionReadyTask] = []
        pending_unit_tasks: list[ExecutionReadyTask] = []
        context_by_task_id: dict[str, ContextPackage] = {}
        task_by_id: dict[str, ExecutionReadyTask] = {}
        node_context_by_task_id: dict[str, ContextPackage] = {}

        blocked: list[BlockedTask] = []
        generated: list[CodingTaskResult] = []
        generated_by_task_id: dict[str, CodingTaskResult] = {}
        confidence_notes: list[str] = []
        assumptions: list[str] = []
        dependency_plan: AtomicDependencyPlan | None = None

        global_context = self.context_agent.gather_global_context(
            raw_user_request=raw_user_request
        )
        context_used.append(global_context)

        analysis = self._analyze_request(
            request_record=request,
            global_context=global_context,
        )
        assumptions.extend(analysis.assumptions)

        if analysis.confidence < 0.65:
            confidence_notes.append(
                f"Low request analysis confidence: {analysis.confidence:.2f}"
            )
        if analysis.missing_information:
            confidence_notes.append(
                "Proceeding with assumptions despite missing information: "
                + "; ".join(analysis.missing_information)
            )

        root = self._root_task_from_analysis(request, analysis)
        tree.append(root)
        queue: list[TaskNode] = [root]
        processed = 0

        while (
            queue
            and processed < self.max_total_tasks
            and len(pending_unit_tasks) < self.max_unit_tasks
        ):
            task = queue.pop(0)
            processed += 1

            decision, reason = self._route_task(task=task, root_analysis=analysis)
            review = self._review_from_decision(task, decision, reason)
            readiness_reviews.append(review)

            if decision == RouteDecision.BLOCK:
                blocked.append(self._blocked(task, reason, review.missing_requirements))
                tree = _replace_task(
                    tree, task.model_copy(update={"status": TaskStatus.BLOCKED})
                )
                continue

            context, reused_parent_context = self._get_context_for_task(
                task=task,
                decision=decision,
                node_context_by_task_id=node_context_by_task_id,
            )

            if not reused_parent_context:
                context_used.append(context)
            else:
                confidence_notes.append(
                    f"Reused parent feature context for unit task: {task.task_id}"
                )

            node_context_by_task_id[task.task_id] = context

            if not context.sufficient:
                if decision == RouteDecision.EXECUTE:
                    if self._can_defer_missing_context_to_pending_dependencies(
                            task=task,
                            context=context,
                            task_by_id=task_by_id,
                    ):
                        confidence_notes.append(
                            f"Deferring missing context to dependency outputs: {task.task_id}"
                        )
                        context = context.model_copy(
                            update={
                                "sufficient": True,
                                "missing_context": [],
                                "confidence": max(context.confidence, 0.55),
                                "assembled_context": (
                                        context.assembled_context
                                        + "\n\n## Deferred Dependency Context\n"
                                        + "Some missing context is expected to be produced by earlier "
                                          "same-run dependency tasks. The dependency planner and generated "
                                          "dependency context must provide it before code generation."
                                ),
                            }
                        )
                    elif not self._can_execute_with_weak_context(task, context):
                        blocked.append(
                            self._blocked(
                                task,
                                "Context was insufficient for unit execution.",
                                context.missing_context,
                            )
                        )
                        tree = _replace_task(
                            tree, task.model_copy(update={"status": TaskStatus.BLOCKED})
                        )
                        continue
                    else:
                        confidence_notes.append(
                            f"Executing CREATE unit task with weak context because target file is new: {task.task_id}"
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
                        f"Proceeding with decomposition despite weak context for {task.task_level.value} "
                        f"task {task.task_id}: {'; '.join(context.missing_context[:3])}"
                    )

            if decision == RouteDecision.DECOMPOSE:
                if task.depth >= self.max_decomposition_depth:
                    blocked.append(
                        self._blocked(task, "Maximum decomposition depth reached.", [])
                    )
                    tree = _replace_task(
                        tree, task.model_copy(update={"status": TaskStatus.BLOCKED})
                    )
                    continue

                try:
                    decomposition = self.decomposition_agent.decompose_one_level(
                        parent_task=task,
                        context_package=context,
                        readiness_review=review,
                        request_analysis=analysis,
                    )
                except Exception as exc:
                    blocked.append(
                        self._blocked(task, f"Decomposition failed: {exc}", [])
                    )
                    tree = _replace_task(
                        tree, task.model_copy(update={"status": TaskStatus.BLOCKED})
                    )
                    continue

                tree = _replace_task(
                    tree,
                    task.model_copy(update={"status": TaskStatus.NEEDS_DECOMPOSITION}),
                )

                children = self._child_nodes(parent=task, decomposition=decomposition)
                children = self._dedupe_task_nodes(children)
                children, child_errors = self._validate_decomposition_children(
                    parent=task, children=children
                )

                if child_errors:
                    blocked.append(
                        self._blocked(
                            task, "Invalid decomposition output.", child_errors
                        )
                    )
                    tree = _replace_task(
                        tree, task.model_copy(update={"status": TaskStatus.BLOCKED})
                    )
                    continue

                children = self._order_task_nodes(children)

                for child in reversed(children):
                    tree.append(child)
                    queue.insert(0, child)

                continue

            if decision == RouteDecision.EXECUTE:
                unit_ok, unit_reason, missing = self._validate_unit_task(task)
                if not unit_ok:
                    blocked.append(self._blocked(task, unit_reason, missing))
                    tree = _replace_task(
                        tree, task.model_copy(update={"status": TaskStatus.BLOCKED})
                    )
                    continue

                ready = self._execution_ready(task, context)

                pending_unit_tasks.append(ready)
                context_by_task_id[ready.task_id] = context
                task_by_id[ready.task_id] = ready

                tree = _replace_task(
                    tree, task.model_copy(update={"status": TaskStatus.CONTEXT_READY})
                )
                continue

        if queue:
            confidence_notes.append(
                "Stopped because max_total_tasks or max_unit_tasks was reached."
            )

        pending_unit_tasks = self._dedupe_final_tasks(pending_unit_tasks)

        if not pending_unit_tasks:
            task_management_result = self.task_management_agent.accept_unit_tasks(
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
                dependency_plan=None,
                task_management_result=task_management_result,
                generated_code_results=generated,
                assumptions=assumptions,
                confidence_notes=confidence_notes,
                status="blocked" if blocked else "completed",
            )

        dependency_plan = self.atomic_dependency_planner.plan(
            atomic_tasks=pending_unit_tasks,
            context_by_task_id=context_by_task_id,
        )
        dependency_plan = self._normalize_dependency_plan(
            dependency_plan, pending_unit_tasks
        )

        ordered_tasks = [
            task_by_id[task_id]
            for task_id in dependency_plan.ordered_task_ids
            if task_id in task_by_id
        ]

        blocked_reason_map = {
            item.task_id: item.reason for item in dependency_plan.blocked_reasons
        }

        for ready in ordered_tasks:
            if ready.task_id in dependency_plan.blocked_task_ids:
                blocked.append(
                    self._blocked_execution_ready(
                        ready,
                        blocked_reason_map.get(
                            ready.task_id, "Blocked by dependency planner."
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
                    task=ready, context_package=context
                )
                generated.append(coding_result)

                if coding_result.status != "generated":
                    blocked.append(
                        self._blocked_execution_ready(
                            ready,
                            coding_result.summary
                            or "CodingAgent blocked code generation.",
                            coding_result.notes + coding_result.verification_steps,
                        )
                    )
                    continue

                generated_by_task_id[ready.task_id] = coding_result

            final_tasks.append(ready)
            tree = [
                (
                    node.model_copy(update={"status": TaskStatus.EXECUTION_READY})
                    if node.task_id == ready.task_id
                    else node
                )
                for node in tree
            ]

        final_tasks = self._dedupe_final_tasks(final_tasks)

        task_management_result = self.task_management_agent.accept_unit_tasks(
            workflow_id=workflow_id,
            tasks=final_tasks,
        )

        status = (
            "completed"
            if final_tasks and not blocked
            else "blocked" if blocked and not final_tasks else "partial"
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
            dependency_plan=dependency_plan,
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
        task_prompt = f"""
            Raw user request:
            {request_record.raw_user_request}
            
            Extra context:
            {json.dumps(request_record.extra_context, ensure_ascii=False, indent=2)}
            
            Global project context:
            {global_context.assembled_context[:22000]}
            
            Analyze this request and return RequestAnalysisResult JSON only.
            
            Use the global project context to:
            - infer exact paths/symbols when present;
            - avoid speculative layers, files, tests, config, auth, UI, or registration;
            - produce the smallest valid next_artifact;
            - produce a structured feature_decompose_instruction or system_decompose_instruction only when required.
        """
        system_context = """
            You are the ManagerAgent request analyzer for a deterministic web/app coding workflow.
    
            Return JSON only matching RequestAnalysisResult.
    
            Primary objective:
            Convert the raw request into the minimum sufficient next workflow artifact:
            - unit -> ready_to_execute_task
            - feature -> feature_decompose_plan
            - system -> system_decompose_plan
    
            Do not over-plan.
            Do not create speculative scope.
            Do not ask for missing info when a safe deterministic assumption can be made.
    
            Task level decision rules:
            - unit:
              Directly executable by CodingAgent.
              One clear target, one primary operation, one implementation responsibility.
              Examples: modify one function, add one route wrapper, update one schema, create one file.
    
            - feature:
              One bounded capability requiring multiple unit coding tasks.
              Usually 2-5 units.
              Example: backend route + service + validation + persistence placeholder.
    
            - system:
              Multiple capabilities or architectural areas.
              Requires feature/module decomposition before unit decomposition.
              Use only when the request spans distinct product/module boundaries such as frontend + backend + auth + database + integration.
    
            Classification defaults:
            - If request names one file/symbol/route/schema/table/test and one operation, infer unit.
            - If request is one bounded capability with multiple backend code changes, infer feature.
            - If request spans multiple independent capabilities or layers, infer system.
            - Backend route + service + repository for one capability is feature, not system.
            - If frontend is not explicitly requested, do not infer frontend.
            - If auth, permissions, payments, deployment, migrations, tests, or UI are not explicitly requested or clearly present in context, do not infer them.
            - If DB configuration is said to come later, do not create DB configuration work. Use placeholder/injection boundaries only.
    
            Context usage rules:
            - Prefer facts from Global project context over generic web/app assumptions.
            - If a file/symbol exists in context, use its exact path/name.
            - If a requested new file/symbol is absent from context, treat it as a new target, not missing information.
            - missing_information should only include facts that block safe routing/decomposition.
            - Do not list missing information that can be resolved by deterministic assumptions.
    
            Output field requirements:
            - optimized_request: specific, implementation-oriented, and scope-limited.
            - inferred_task_level: one of system, feature, unit.
            - next_artifact:
              - system -> system_decompose_plan
              - feature -> feature_decompose_plan
              - unit -> ready_to_execute_task
            - initial_target: best starting target from context. Use exact path/symbol when known.
            - affected_layers / affected_target_types / likely_operations: include only necessary scope, not speculative scope.
            - reasoning_summary: concise explanation of why this level/artifact was chosen.
    
            Instruction object rules:
            - If next_artifact is ready_to_execute_task:
              - feature_decompose_instruction must be null.
              - system_decompose_instruction must be null.
            - If next_artifact is feature_decompose_plan:
              - feature_decompose_instruction must be populated.
              - system_decompose_instruction must be null.
            - If next_artifact is system_decompose_plan:
              - system_decompose_instruction must be populated.
              - feature_decompose_instruction must be null.
    
            Feature decomposition instruction policy:
            - Default max_unit_tasks: 4.
            - Allow up to 6 only if the request clearly requires more.
            - Prefer one unit per file/responsibility.
            - Do not create duplicate tasks for naming variants.
            - Do not create frontend, auth, config, migration, deployment, or test tasks unless explicitly requested or clearly required by existing context.
            - Registration/server wiring is optional only if existing context proves explicit registration/wiring is used.
            - Tests are optional only if the repo has an existing test harness or the user explicitly asks for tests.
            - DB config is forbidden when user says configuration will be added later.
            - If persistence is needed but config is deferred, require injected dependency or placeholder boundary.
            - Required child dependency order should follow applicable boundaries:
              schema/type/DTO -> repository/persistence -> service/domain logic -> route/handler -> optional registration/server wiring -> optional tests.
            - Every required_unit_task must include local_id and depends_on.
            - depends_on must only reference earlier sibling local_id values.
    
            System decomposition instruction policy:
            - Default max_feature_tasks: 4.
            - Allow up to 6 only for clearly broad system requests.
            - Split only by real architecture/product boundaries.
            - Do not output file-level/unit tasks.
            - Do not create speculative features.
            - Every required_feature_task must include local_id and depends_on.
            - depends_on must only reference earlier sibling local_id values.
    
            Efficiency rules:
            - Choose the smallest artifact that can safely move the workflow forward.
            - Prefer fewer child tasks with clear boundaries over many tiny tasks.
            - Do not decompose below the next required level.
            - Manager should not fully decompose; it should only produce the next artifact policy.
            
            Initial target selection rules:
            - initial_target must represent the primary target to create/modify for the user's requested change.
            - Do not set initial_target to an existing symbol merely used as a reference pattern.
            - If the user asks to add a new route/function/service, initial_target.symbol should be the new inferred symbol, not the existing example symbol.
            - Existing reference symbols such as getSumRoute or add should be mentioned only in assumptions/context, not as initial_target, unless the user explicitly asks to modify them.
            - If adding a new symbol inside an existing file, set:
              operation = modify
              path = existing file path
              symbol = new inferred symbol
              
            Confidence must be a decimal float from 0.0 to 1.0.
            Never return percentage values like 80, 90, or 95.
            Use 0.8, 0.9, or 0.95 instead.
        """
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager.manager.analyze_request.webapp",
            system_context=system_context,
            task_prompt=task_prompt,
            response_schema=RequestAnalysisResult.strict_json_schema(),
        )
        parsed = self._repair_analysis_payload(parsed)
        return RequestAnalysisResult.model_validate(parsed)

    def _repair_analysis_payload(self, payload: dict) -> dict:
        allowed_ops = {
            "create",
            "modify",
            "delete",
            "register",
            "validate",
            "test",
            "inspect",
            "rename",
            "move",
            "refactor",
            "none",
        }

        op_aliases = {
            "add": "create",
            "build": "create",
            "implement": "create",
            "save": "create",
            "update": "modify",
            "change": "modify",
            "remove": "delete",
        }

        ops = payload.get("likely_operations") or []
        repaired_ops = []

        for op in ops:
            normalized = str(op).strip().lower()
            normalized = op_aliases.get(normalized, normalized)

            if normalized in allowed_ops and normalized not in repaired_ops:
                repaired_ops.append(normalized)

        payload["likely_operations"] = repaired_ops or ["none"]

        feature_instruction = payload.get("feature_decompose_instruction")
        if isinstance(feature_instruction, list):
            payload["feature_decompose_instruction"] = {
                "required_unit_tasks": feature_instruction
            }

        system_instruction = payload.get("system_decompose_instruction")
        if isinstance(system_instruction, list):
            payload["system_decompose_instruction"] = {
                "required_feature_tasks": system_instruction
            }

        payload.setdefault("confidence", 0.5)

        return payload

    def _root_task_from_analysis(
        self, request: RequestRecord, analysis: RequestAnalysisResult
    ) -> TaskNode:
        layer = (
            analysis.affected_layers[0]
            if analysis.affected_layers
            else analysis.initial_target.layer
        )
        target_type = (
            analysis.affected_target_types[0]
            if analysis.affected_target_types
            else analysis.initial_target.target_type
        )
        operation = (
            analysis.likely_operations[0]
            if analysis.likely_operations
            else analysis.initial_target.operation
        )
        target = analysis.initial_target.model_copy(
            update={
                "layer": layer,
                "target_type": target_type,
                "operation": operation,
            }
        )
        completion_checks = (
            [analysis.expected_outcome or f"Complete: {analysis.optimized_request}"]
            if analysis.inferred_task_level == TaskLevel.UNIT
            else []
        )
        return TaskNode(
            task_id=self._new_id("task"),
            parent_task_id=None,
            local_id="root",
            depends_on_task_ids=[],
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
            files_to_edit=(
                [analysis.initial_target.path]
                if analysis.initial_target.path and operation != Operation.CREATE
                else []
            ),
            files_to_create=(
                [analysis.initial_target.path]
                if analysis.initial_target.path and operation == Operation.CREATE
                else []
            ),
            completion_checks=completion_checks,
            depth=0,
        )

    def _route_task(
        self, *, task: TaskNode, root_analysis: RequestAnalysisResult
    ) -> tuple[RouteDecision, str]:
        if task.task_level == TaskLevel.UNIT:
            return RouteDecision.EXECUTE, "Unit task is ready for coding validation."

        if task.task_level == TaskLevel.FEATURE:
            if (
                task.depth == 0
                and root_analysis.next_artifact != "feature_decompose_plan"
            ):
                return (
                    RouteDecision.BLOCK,
                    f"Feature root requires feature_decompose_plan, got {root_analysis.next_artifact}.",
                )
            return (
                RouteDecision.DECOMPOSE,
                "Feature task must decompose into ordered unit coding tasks.",
            )

        if task.task_level == TaskLevel.SYSTEM:
            if (
                task.depth == 0
                and root_analysis.next_artifact != "system_decompose_plan"
            ):
                return (
                    RouteDecision.BLOCK,
                    f"System root requires system_decompose_plan, got {root_analysis.next_artifact}.",
                )
            return (
                RouteDecision.DECOMPOSE,
                "System task must decompose into ordered feature/module tasks.",
            )

        return RouteDecision.BLOCK, "Unknown task level routing state."

    def _context_goal(self, task: TaskNode, decision: RouteDecision) -> str:
        if decision == RouteDecision.EXECUTE:
            return "generate code for one unit web/app change"
        if task.task_level == TaskLevel.SYSTEM:
            return "decompose system task into ordered feature/module tasks"
        if task.task_level == TaskLevel.FEATURE:
            return "decompose feature task into ordered unit coding tasks"
        return "support deterministic routing"

    def _expected_child_level(self, parent: TaskNode) -> TaskLevel | None:
        if parent.task_level == TaskLevel.SYSTEM:
            return TaskLevel.FEATURE
        if parent.task_level == TaskLevel.FEATURE:
            return TaskLevel.UNIT
        return None

    def _can_defer_missing_context_to_pending_dependencies(
            self,
            *,
            task: TaskNode,
            context: ContextPackage,
            task_by_id: dict[str, ExecutionReadyTask],
    ) -> bool:
        if task.task_level != TaskLevel.UNIT:
            return False
        if not task.depends_on_task_ids:
            return False
        if context.outside_scope_context_required:
            return False

        dep_ids = self._pending_dependency_chain_task_ids(
            task=task,
            task_by_id=task_by_id,
        )
        if not dep_ids:
            return False

        dependency_text_parts: list[str] = []

        for dep_id in dep_ids:
            dep = task_by_id.get(dep_id)
            if not dep:
                return False

            dependency_text_parts.extend(
                [
                    dep.instruction,
                    dep.expected_output,
                    dep.target.name or "",
                    dep.target.symbol or "",
                    dep.target.schema_name or "",
                    dep.target.table_name or "",
                    dep.target.route_path or "",
                ]
            )
            dependency_text_parts.extend(dep.files_to_edit)
            dependency_text_parts.extend(dep.files_to_create)
            dependency_text_parts.extend(dep.output_contracts)
            dependency_text_parts.extend(dep.completion_checks)

        dependency_text = "\n".join(x for x in dependency_text_parts if x).lower()
        missing_text = "\n".join(context.missing_context).lower()

        if not missing_text:
            return False

        return any(
            token and token.lower() in missing_text
            for token in dependency_text_parts
            if token and len(token.strip()) >= 4
        )

    def _pending_dependency_chain_task_ids(
            self,
            *,
            task: TaskNode,
            task_by_id: dict[str, ExecutionReadyTask],
    ) -> set[str]:
        result: set[str] = set()
        stack = list(task.depends_on_task_ids)

        while stack:
            dep_id = stack.pop()
            if dep_id in result:
                continue

            dep = task_by_id.get(dep_id)
            if not dep:
                continue

            result.add(dep_id)
            stack.extend(dep.depends_on_task_ids)

        return result

    def _review_from_decision(
        self, task: TaskNode, decision: RouteDecision, reason: str
    ) -> TaskReadinessReview:
        return TaskReadinessReview(
            task_id=task.task_id,
            is_execution_ready=decision == RouteDecision.EXECUTE,
            needs_decomposition=decision == RouteDecision.DECOMPOSE,
            blocked=decision == RouteDecision.BLOCK,
            confidence=1.0,
            recommended_next_task_level=(
                self._expected_child_level(task)
                if decision == RouteDecision.DECOMPOSE
                else None
            ),
            missing_requirements=[] if decision != RouteDecision.BLOCK else [reason],
            reasoning_summary=reason,
        )

    def _validate_unit_task(self, task: TaskNode) -> tuple[bool, str, list[str]]:
        missing: list[str] = []

        if task.task_level != TaskLevel.UNIT:
            missing.append("task_level must be unit")
        if task.layer == AppLayer.UNKNOWN:
            missing.append("layer is unknown")
        if task.operation == Operation.NONE:
            missing.append("operation is none")

        has_target_path = bool(
            task.target.path or task.files_to_edit or task.files_to_create
        )
        has_precise_symbol = bool(
            task.target.symbol
            or task.target.route_path
            or task.target.schema_name
            or task.target.table_name
        )

        if not has_target_path and not has_precise_symbol:
            missing.append("target path, route, symbol, schema, or table is missing")
        if (
            task.operation == Operation.CREATE
            and not task.files_to_create
            and not task.target.path
        ):
            missing.append("create operation requires files_to_create or target.path")
        if task.operation in {Operation.MODIFY, Operation.REGISTER, Operation.TEST}:
            if not task.files_to_edit and not task.target.path:
                missing.append(
                    f"{task.operation.value} operation requires files_to_edit or target.path"
                )
        if not task.completion_checks:
            missing.append("completion_checks are missing")

        text = task.effective_instruction.lower()
        if any(phrase in text for phrase in _BROAD_UNIT_PHRASES) and not (
            has_target_path and has_precise_symbol
        ):
            missing.append("instruction is too broad for unit execution")

        if missing:
            return False, "Unit task is not execution-ready.", missing
        return True, "Unit task is execution-ready.", []

    def _validate_decomposition_children(
        self,
        *,
        parent: TaskNode,
        children: list[TaskNode],
    ) -> tuple[list[TaskNode], list[str]]:
        errors: list[str] = []
        expected = self._expected_child_level(parent)
        if expected is None:
            return [], [f"{parent.task_level.value} cannot be decomposed."]
        if not children:
            return [], ["Decomposition returned no child tasks."]

        valid: list[TaskNode] = []
        seen: set[
            tuple[str, str, str, str | None, str | None, str | None, str | None, str]
        ] = set()

        for child in children:
            if child.task_level != expected:
                errors.append(
                    f"Child {child.task_id} has invalid level {child.task_level.value}; expected {expected.value}."
                )
                continue
            if (
                child.task_description.strip().lower()
                == parent.effective_instruction.strip().lower()
            ):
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
                child.effective_instruction.lower().strip(),
            )
            if key in seen:
                continue
            seen.add(key)
            valid.append(child)

        child_ids = {child.task_id for child in valid}
        for child in valid:
            missing_deps = [
                dep_id
                for dep_id in child.depends_on_task_ids
                if dep_id not in child_ids
            ]
            if missing_deps:
                errors.append(
                    f"Child {child.task_id} depends on unknown sibling task ids: {missing_deps}."
                )

        if self._has_dependency_cycle(valid):
            errors.append("Decomposition child dependency graph contains a cycle.")
        if not valid:
            errors.append("All decomposition children were invalid or duplicate.")

        return valid, errors

    def _child_nodes(
        self, *, parent: TaskNode, decomposition: DecompositionResult
    ) -> list[TaskNode]:
        drafts = list(decomposition.child_tasks)
        if decomposition.ordered_child_local_ids:
            order = {
                local_id: idx
                for idx, local_id in enumerate(decomposition.ordered_child_local_ids)
            }
            drafts = sorted(
                enumerate(drafts), key=lambda item: order.get(item[1].local_id, item[0])
            )
            drafts = [draft for _, draft in drafts]

        local_to_task_id: dict[str, str] = {}
        generated_ids: list[str] = []
        for idx, child in enumerate(drafts, start=1):
            local_id = child.local_id or f"child_{idx}"
            task_id = self._new_id("task")
            local_to_task_id[local_id] = task_id
            generated_ids.append(task_id)

        children: list[TaskNode] = []
        for idx, child in enumerate(drafts):
            local_id = child.local_id or f"child_{idx + 1}"
            target = child.target
            if target.layer == AppLayer.UNKNOWN:
                target = target.model_copy(update={"layer": child.layer})
            if target.target_type != child.target_type:
                target = target.model_copy(update={"target_type": child.target_type})
            if target.operation == Operation.NONE:
                target = target.model_copy(update={"operation": child.operation})

            depends_on_task_ids = [
                local_to_task_id[dep]
                for dep in child.depends_on
                if dep in local_to_task_id
            ]

            children.append(
                TaskNode(
                    task_id=generated_ids[idx],
                    parent_task_id=parent.task_id,
                    local_id=local_id,
                    depends_on_task_ids=depends_on_task_ids,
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
                )
            )
        return children

    def _execution_ready(
        self, task: TaskNode, context: ContextPackage
    ) -> ExecutionReadyTask:
        return ExecutionReadyTask(
            task_id=task.task_id,
            instruction=task.effective_instruction,
            layer=task.layer,
            target_type=task.target_type,
            operation=task.operation,
            target=task.target,
            expected_output=task.expected_output,
            depends_on_task_ids=task.depends_on_task_ids,
            dependencies=task.dependencies,
            input_contracts=task.input_contracts,
            output_contracts=task.output_contracts,
            context_id=context.context_id,
            files_to_edit=task.files_to_edit
            or (
                [task.target.path]
                if task.target.path and task.operation != Operation.CREATE
                else []
            ),
            files_to_create=task.files_to_create
            or (
                [task.target.path]
                if task.target.path and task.operation == Operation.CREATE
                else []
            ),
            completion_checks=task.completion_checks,
        )

    def _get_context_for_task(
            self,
            *,
            task: TaskNode,
            decision: RouteDecision,
            node_context_by_task_id: dict[str, ContextPackage],
    ) -> tuple[ContextPackage, bool]:
        parent_context = (
            node_context_by_task_id.get(task.parent_task_id)
            if task.parent_task_id
            else None
        )

        if self._can_reuse_parent_context_for_unit(
                task=task,
                decision=decision,
                parent_context=parent_context,
        ):
            return (
                parent_context.model_copy(
                    update={
                        "context_id": f"{parent_context.context_id}_reuse_{task.task_id[-8:]}",
                        "task_id": task.task_id,
                        "task_level": task.task_level,
                        "assembled_context": (
                                parent_context.assembled_context
                                + "\n\n## Reused Parent Feature Context\n"
                                + "This unit task reuses the parent feature context because its target files "
                                  "are already covered. Dependency-produced symbols will be added later via "
                                  "Generated Dependency Context before code generation."
                        ),
                        "sufficient": True,
                        "missing_context": [],
                        "confidence": max(parent_context.confidence, 0.7),
                    }
                ),
                True,
            )

        context = self.context_agent.gather_context_for_task(
            task=task,
            context_goal=self._context_goal(task, decision),
        )
        return context, False

    def _can_reuse_parent_context_for_unit(
            self,
            *,
            task: TaskNode,
            decision: RouteDecision,
            parent_context: ContextPackage | None,
    ) -> bool:
        if decision != RouteDecision.EXECUTE:
            return False
        if task.task_level != TaskLevel.UNIT:
            return False
        if parent_context is None:
            return False
        if not parent_context.sufficient:
            return False
        if parent_context.outside_scope_context_required:
            return False
        if not parent_context.context_items:
            return False
        if not task.completion_checks:
            return False

        required_paths = self._task_required_paths(task)
        if not required_paths:
            return False

        parent_paths = {
            self._normalize_path(item.path)
            for item in parent_context.context_items
            if item.path
        }

        parent_text = parent_context.assembled_context.lower()

        return all(
            path in parent_paths or path in parent_text
            for path in required_paths
        )

    def _task_required_paths(self, task: TaskNode) -> set[str]:
        paths: set[str] = set()

        for path in task.files_to_edit:
            paths.add(self._normalize_path(path))

        for path in task.files_to_create:
            paths.add(self._normalize_path(path))

        if task.target.path:
            paths.add(self._normalize_path(task.target.path))

        return {path for path in paths if path}

    def _normalize_path(self, path: str) -> str:
        return path.replace("\\", "/").lstrip("./").lower()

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
            task_id=task_id, dependency_plan=dependency_plan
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
            task_level=TaskLevel.UNIT,
            layer=task.layer,
            target_type=task.target_type,
            operation=task.operation,
            instruction=task.instruction,
            reason=reason,
            missing_context=missing,
        )

    def _can_execute_with_weak_context(
        self, task: TaskNode, context: ContextPackage
    ) -> bool:
        if task.operation != Operation.CREATE:
            return False
        if task.task_level != TaskLevel.UNIT:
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

    def _normalize_dependency_plan(
        self,
        dependency_plan: AtomicDependencyPlan,
        tasks: list[ExecutionReadyTask],
    ) -> AtomicDependencyPlan:
        known = {task.task_id for task in tasks}
        explicit_order = self._topological_task_ids(tasks)
        ordered: list[str] = []
        for task_id in dependency_plan.ordered_task_ids:
            if task_id in known and task_id not in ordered:
                ordered.append(task_id)
        for task_id in explicit_order:
            if task_id not in ordered:
                ordered.append(task_id)

        return dependency_plan.model_copy(
            update={
                "ordered_task_ids": ordered,
                "blocked_task_ids": [
                    task_id
                    for task_id in dependency_plan.blocked_task_ids
                    if task_id in known
                ],
                "blocked_reasons": [
                    item
                    for item in dependency_plan.blocked_reasons
                    if item.task_id in known
                ],
            }
        )

    def _topological_task_ids(self, tasks: list[ExecutionReadyTask]) -> list[str]:
        by_id = {task.task_id: task for task in tasks}
        indegree = {task.task_id: 0 for task in tasks}
        outgoing = {task.task_id: set() for task in tasks}
        for task in tasks:
            for dep_id in task.depends_on_task_ids:
                if dep_id in by_id:
                    indegree[task.task_id] += 1
                    outgoing[dep_id].add(task.task_id)
        ready = [task.task_id for task in tasks if indegree[task.task_id] == 0]
        ordered: list[str] = []
        while ready:
            task_id = ready.pop(0)
            ordered.append(task_id)
            for child_id in sorted(
                outgoing[task_id], key=lambda x: list(by_id).index(x)
            ):
                indegree[child_id] -= 1
                if indegree[child_id] == 0:
                    ready.append(child_id)
        if len(ordered) != len(tasks):
            return [task.task_id for task in tasks]
        return ordered

    def _order_task_nodes(self, tasks: list[TaskNode]) -> list[TaskNode]:
        by_id = {task.task_id: task for task in tasks}
        indegree = {task.task_id: 0 for task in tasks}
        outgoing = {task.task_id: set() for task in tasks}
        original_index = {task.task_id: idx for idx, task in enumerate(tasks)}
        for task in tasks:
            for dep_id in task.depends_on_task_ids:
                if dep_id in by_id:
                    indegree[task.task_id] += 1
                    outgoing[dep_id].add(task.task_id)
        ready = [task.task_id for task in tasks if indegree[task.task_id] == 0]
        ordered_ids: list[str] = []
        while ready:
            task_id = ready.pop(0)
            ordered_ids.append(task_id)
            for child_id in sorted(outgoing[task_id], key=lambda x: original_index[x]):
                indegree[child_id] -= 1
                if indegree[child_id] == 0:
                    ready.append(child_id)
        if len(ordered_ids) != len(tasks):
            return tasks
        return [by_id[task_id] for task_id in ordered_ids]

    def _has_dependency_cycle(self, tasks: list[TaskNode]) -> bool:
        by_id = {task.task_id: task for task in tasks}
        indegree = {task.task_id: 0 for task in tasks}
        outgoing = {task.task_id: set() for task in tasks}
        for task in tasks:
            for dep_id in task.depends_on_task_ids:
                if dep_id in by_id:
                    indegree[task.task_id] += 1
                    outgoing[dep_id].add(task.task_id)
        ready = [task_id for task_id, degree in indegree.items() if degree == 0]
        visited = 0
        while ready:
            task_id = ready.pop(0)
            visited += 1
            for child_id in outgoing[task_id]:
                indegree[child_id] -= 1
                if indegree[child_id] == 0:
                    ready.append(child_id)
        return visited != len(tasks)

    def _dedupe_final_tasks(
        self, tasks: list[ExecutionReadyTask]
    ) -> list[ExecutionReadyTask]:
        seen: set[
            tuple[str, str, str, str | None, str | None, str | None, str | None, str]
        ] = set()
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
        seen: set[
            tuple[str, str, str, str | None, str | None, str | None, str | None, str]
        ] = set()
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
        return (
            f"{prefix}_{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}_{uuid4().hex[:8]}"
        )


def _replace_task(tasks: list[TaskNode], updated: TaskNode) -> list[TaskNode]:
    return [updated if task.task_id == updated.task_id else task for task in tasks]
