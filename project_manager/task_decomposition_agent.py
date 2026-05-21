from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .config import ProjectConfig
from .contracts import (
    AtomicTaskDraft,
    ChildTaskDraft,
    ContextPackage,
    DecompositionResult,
    FeatureDecomposePlanResult,
    FeatureTaskDraft,
    RequestAnalysisResult,
    SystemDecomposePlanResult,
    TaskLevel,
    TaskNode,
    TaskReadinessReview,
)
from .llm_utils import build_default_llm_client, run_llm_json


@dataclass(slots=True)
class TaskDecompositionAgent:
    """
    Decomposes exactly one workflow level:
        system  -> feature
        feature -> unit

    Manager request_analysis is guidance only. Runtime dispatch is based on parent_task.task_level,
    so feature children produced from a system plan can still decompose into unit tasks.
    """

    llm_client: Any
    config: Any

    @classmethod
    def build(
        cls,
        *,
        project_config: ProjectConfig,
        llm_client: Any | None = None,
    ) -> "TaskDecompositionAgent":
        if llm_client is None:
            llm_client = build_default_llm_client(
                api_key=project_config.openai_api_key,
                default_model=project_config.context_agent.model,
                provider=project_config.default_llm_provider,
            )
        return cls(llm_client=llm_client, config=project_config.decompose_agent)

    def decompose_one_level(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
        request_analysis: RequestAnalysisResult,
    ) -> DecompositionResult:
        if parent_task.task_level == TaskLevel.SYSTEM:
            return self._decompose_system_to_features(
                parent_task=parent_task,
                context_package=context_package,
                readiness_review=readiness_review,
                request_analysis=request_analysis,
            )

        if parent_task.task_level == TaskLevel.FEATURE:
            return self._decompose_feature_to_units(
                parent_task=parent_task,
                context_package=context_package,
                readiness_review=readiness_review,
                request_analysis=request_analysis,
            )

        if parent_task.task_level == TaskLevel.UNIT:
            raise ValueError("Unit tasks should not be sent to TaskDecompositionAgent.")

        raise ValueError(
            f"Unsupported task level for decomposition: {parent_task.task_level}"
        )

    def _decompose_system_to_features(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
        request_analysis: RequestAnalysisResult,
    ) -> DecompositionResult:
        prompt = self._system_plan_prompt(
            parent_task=parent_task,
            context_package=context_package,
            readiness_review=readiness_review,
            request_analysis=request_analysis,
        )

        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager.decompose.system_to_features",
            system_context=self._system_plan_system_instruction(),
            task_prompt=prompt,
            response_schema=SystemDecomposePlanResult.strict_json_schema(),
        )

        parsed["parent_task_id"] = parent_task.task_id
        parsed["from_task_level"] = parent_task.task_level.value
        parsed["to_task_level"] = "feature"

        plan = SystemDecomposePlanResult.model_validate(parsed)
        children = [
            self._feature_draft_to_child_task(child) for child in plan.child_features
        ]

        return DecompositionResult(
            parent_task_id=parent_task.task_id,
            from_task_level=parent_task.task_level,
            to_task_level=TaskLevel.FEATURE,
            ordered_child_local_ids=plan.ordered_feature_local_ids,
            child_tasks=children,
            notes=plan.notes,
        )

    def _decompose_feature_to_units(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
        request_analysis: RequestAnalysisResult,
    ) -> DecompositionResult:
        prompt = self._feature_plan_prompt(
            parent_task=parent_task,
            context_package=context_package,
            readiness_review=readiness_review,
            request_analysis=request_analysis,
        )

        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager.decompose.feature_to_units",
            system_context=self._feature_plan_system_instruction(),
            task_prompt=prompt,
            response_schema=FeatureDecomposePlanResult.strict_json_schema(),
        )

        parsed["parent_task_id"] = parent_task.task_id
        parsed["from_task_level"] = parent_task.task_level.value
        parsed["to_task_level"] = "unit"

        plan = FeatureDecomposePlanResult.model_validate(parsed)
        children = [
            self._unit_draft_to_child_task(child) for child in plan.atomic_tasks
        ]

        return DecompositionResult(
            parent_task_id=parent_task.task_id,
            from_task_level=parent_task.task_level,
            to_task_level=TaskLevel.UNIT,
            ordered_child_local_ids=plan.ordered_unit_local_ids,
            child_tasks=children,
            notes=plan.notes,
        )

    def _system_plan_prompt(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
        request_analysis: RequestAnalysisResult,
    ) -> str:
        return f"""
Parent system task:
{json.dumps(parent_task.to_payload(), ensure_ascii=False, indent=2)}

Manager request analysis:
{json.dumps(request_analysis.to_payload(), ensure_ascii=False, indent=2)}

Manager decompose instructions:
{json.dumps(request_analysis.decompose_instructions, ensure_ascii=False, indent=2)}

Readiness review:
{json.dumps(readiness_review.to_payload(), ensure_ascii=False, indent=2)}

Context package:
{context_package.assembled_context[:22000]}

Return JSON only.

Output schema: SystemDecomposePlanResult.

Required output behavior:
- Break this system task into feature/module tasks only.
- Every child feature must have a unique local_id, e.g. "feature_database", "feature_backend_api", "feature_tests".
- Every child feature must include depends_on containing only local_id values from sibling child_features.
- ordered_feature_local_ids must include every child feature local_id exactly once in safe execution order.
- Do not create file-level unit coding tasks here.
- Preserve all parent requirements.
"""

    def _feature_plan_prompt(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
        request_analysis: RequestAnalysisResult,
    ) -> str:
        return f"""
Parent feature task:
{json.dumps(parent_task.to_payload(), ensure_ascii=False, indent=2)}

Root manager request analysis:
{json.dumps(request_analysis.to_payload(), ensure_ascii=False, indent=2)}

Root manager decompose instructions:
{json.dumps(request_analysis.feature_decompose_instruction.model_dump(), ensure_ascii=False, indent=2)}{json.dumps(request_analysis.feature_decompose_instruction.model_dump(), ensure_ascii=False, indent=2)}

Readiness review:
{json.dumps(readiness_review.to_payload(), ensure_ascii=False, indent=2)}

Context package:
{context_package.assembled_context[:22000]}

Return JSON only.

Output schema: FeatureDecomposePlanResult.

Required output behavior:
- Break this feature into unit coding tasks only.
- Every unit task must have a unique local_id, e.g. "unit_schema", "unit_repository", "unit_service", "unit_route", "unit_registration", "unit_tests".
- Every unit task must include depends_on containing only local_id values from sibling atomic_tasks.
- ordered_unit_local_ids must include every unit local_id exactly once in safe execution order.
- Each unit task must have one primary operation and one primary target.
- Every unit task should include files_to_edit or files_to_create when inferable.
- Every unit task must include completion_checks.
"""

    def _system_plan_system_instruction(self) -> str:
        return """
You are the System Decomposition Agent.

Your job:
- Convert a system-level request into ordered feature/module tasks.

Rules:
- Output feature/module tasks only.
- Do not output unit file-level tasks.
- Preserve all user requirements.
- Split by product boundary, module boundary, or app layer.
- Every child feature must have local_id and depends_on.
- ordered_feature_local_ids must be topologically valid.
- Put foundational work before dependents: database/contracts before backend API, backend API before frontend/integration, implementation before tests.
- Include backend/database/test/config features only when required.
- Do not assume frontend unless requested or proven by context.
- Return valid JSON only.
"""

    def _feature_plan_system_instruction(self) -> str:
        return """
You are the Feature Decomposition Agent.

Your job:
- Convert one bounded feature into ordered unit coding tasks.

Rules:
- Output unit coding tasks only.
- Do not output feature-level tasks.
- Every unit must have local_id and depends_on.
- ordered_unit_local_ids must be topologically valid.
- Each unit task should have one primary operation and one primary target.
- Prefer this dependency order when applicable:
  1. schema/type/contract
  2. repository/data access
  3. service/domain logic
  4. route/handler
  5. registration/server wiring
  6. tests
- Do not create vague tasks like "implement backend".
- Every unit task must include files_to_edit or files_to_create when inferable.
- Every unit task must include completion_checks.
- Return valid JSON only.
"""

    def _feature_draft_to_child_task(self, draft: FeatureTaskDraft) -> ChildTaskDraft:
        layer = (
            draft.affected_layers[0] if draft.affected_layers else draft.target.layer
        )
        return ChildTaskDraft(
            local_id=draft.local_id,
            depends_on=draft.depends_on,
            task_description=draft.task_description,
            task_level=TaskLevel.FEATURE,
            layer=layer,
            target_type=draft.target_type,
            operation=draft.operation,
            expected_output=draft.expected_output,
            target=draft.target,
            dependencies=draft.dependencies,
            input_contracts=draft.input_contracts,
            output_contracts=draft.output_contracts,
            files_to_edit=[],
            files_to_create=[],
            completion_checks=draft.acceptance_checks,
        )

    def _unit_draft_to_child_task(self, draft: AtomicTaskDraft) -> ChildTaskDraft:
        return ChildTaskDraft(
            local_id=draft.local_id,
            depends_on=draft.depends_on,
            task_description=draft.task_description,
            task_level=TaskLevel.UNIT,
            layer=draft.layer,
            target_type=draft.target_type,
            operation=draft.operation,
            expected_output=draft.expected_output,
            target=draft.target,
            dependencies=draft.dependencies,
            input_contracts=draft.input_contracts,
            output_contracts=draft.output_contracts,
            files_to_edit=draft.files_to_edit,
            files_to_create=draft.files_to_create,
            completion_checks=draft.completion_checks,
        )
