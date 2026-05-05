from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .config import ProjectConfig
from .contracts import (
    ChildTaskDraft,
    ContextPackage,
    DecompositionResult,
    NEXT_LOWER_TASK_LEVEL,
    TaskLevel,
    TaskNode,
    TaskReadinessReview,
)
from .llm_utils import build_default_llm_client, run_llm_json


@dataclass(slots=True)
class TaskDecompositionAgent:
    """
    Manager-facing API stays the same:
        decompose_one_level(...)

    Internally dispatches by task level:
        request    -> feature
        feature    -> change_set
        change_set -> atomic_change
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
                default_model=project_config.decompose_agent.model,
            )
        return cls(llm_client=llm_client, config=project_config.decompose_agent)

    def decompose_one_level(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
    ) -> DecompositionResult:
        if parent_task.task_level == TaskLevel.REQUEST:
            return self._decompose_request_to_feature(
                parent_task=parent_task,
                context_package=context_package,
                readiness_review=readiness_review,
            )

        if parent_task.task_level == TaskLevel.FEATURE:
            return self._decompose_feature_to_change_set(
                parent_task=parent_task,
                context_package=context_package,
                readiness_review=readiness_review,
            )

        if parent_task.task_level == TaskLevel.CHANGE_SET:
            return self._decompose_change_set_to_atomic(
                parent_task=parent_task,
                context_package=context_package,
                readiness_review=readiness_review,
            )

        raise ValueError("Cannot decompose below atomic_change.")

    # ------------------------------------------------------------
    # request -> feature
    # ------------------------------------------------------------

    def _decompose_request_to_feature(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
    ) -> DecompositionResult:
        prompt = self._base_prompt(
            parent_task=parent_task,
            context_package=context_package,
            readiness_review=readiness_review,
            to_level=TaskLevel.FEATURE,
            extra_rules="""
REQUEST -> FEATURE rules:
- Produce user/business-visible feature slices.
- Usually produce 1-3 feature children.
- Preserve every major requirement from the original request.
- If parent mentions API/route/endpoints, at least one feature must explicitly include route/API work.
- If parent mentions database/MongoDB/persistence, at least one feature must explicitly include persistence/data work.
- If parent mentions tests, at least one feature must explicitly include test work.
- Do not create atomic file-level tasks here.
- Do not overfit to one technical area and drop other requested areas.
""",
        )
        return self._run(
            name="project_manager.decompose.request_to_feature",
            parent_task=parent_task,
            to_level=TaskLevel.FEATURE,
            prompt=prompt,
        )

    # ------------------------------------------------------------
    # feature -> change_set
    # ------------------------------------------------------------

    def _decompose_feature_to_change_set(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
    ) -> DecompositionResult:
        prompt = self._base_prompt(
            parent_task=parent_task,
            context_package=context_package,
            readiness_review=readiness_review,
            to_level=TaskLevel.CHANGE_SET,
            extra_rules="""
FEATURE -> CHANGE_SET rules:
- Produce technical implementation groups.
- Each change_set should represent one technical area, not one whole feature.
- Preserve all feature requirements.
- Split by web/app target type when applicable:
  1. schema/type/contract
  2. repository/data access
  3. service/domain logic
  4. route/handler
  5. registration/server wiring
  6. tests
  7. config/package dependency if required
- If parent mentions API/route/endpoints, include a route/handler change_set.
- If parent mentions server wiring/registration, include a registration/config change_set.
- If parent mentions database/MongoDB, include data/schema/repository change_sets.
- Do not collapse repository + service + route into one change_set.
- Do not create atomic file-level tasks here.
""",
        )
        return self._run(
            name="project_manager.decompose.feature_to_change_set",
            parent_task=parent_task,
            to_level=TaskLevel.CHANGE_SET,
            prompt=prompt,
        )

    # ------------------------------------------------------------
    # change_set -> atomic_change
    # ------------------------------------------------------------

    def _decompose_change_set_to_atomic(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
    ) -> DecompositionResult:
        expected_paths = sorted(
            set(parent_task.files_to_create + parent_task.files_to_edit)
        )

        prompt = self._base_prompt(
            parent_task=parent_task,
            context_package=context_package,
            readiness_review=readiness_review,
            to_level=TaskLevel.ATOMIC_CHANGE,
            extra_rules=f"""
CHANGE_SET -> ATOMIC_CHANGE rules:
- Produce executable file/symbol-level coding tasks.
- One atomic task must touch exactly one primary target file.
- One atomic task must perform exactly one primary operation.
- If the parent has multiple files_to_create/files_to_edit, produce at least one atomic task per file.
- Parent expected paths that must be covered:
{json.dumps(expected_paths, ensure_ascii=False, indent=2)}
- Do not merge types + repository + service + route into one atomic task.
- Do not produce a single atomic task if the parent names multiple deliverables.
- Atomic children must include:
  - task_level="atomic_change"
  - layer
  - target_type
  - operation
  - target.path
  - files_to_create OR files_to_edit
  - completion_checks
- If operation=create, target file may not exist yet. That is okay.
- If operation=modify/register/test, target file must be an existing indexed file when possible.
- If parent mentions API/route/endpoints, create route atomic task.
- Route creation should normally be separate from route registration/server wiring.
- If no test structure exists, do not invent test framework, but note test task can be blocked/omitted.
""",
        )
        return self._run(
            name="project_manager.decompose.change_set_to_atomic",
            parent_task=parent_task,
            to_level=TaskLevel.ATOMIC_CHANGE,
            prompt=prompt,
        )

    # ------------------------------------------------------------
    # shared prompt/run helpers
    # ------------------------------------------------------------

    def _base_prompt(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        readiness_review: TaskReadinessReview,
        to_level: TaskLevel,
        extra_rules: str,
    ) -> str:
        from_level = parent_task.task_level

        return f"""
You are the TaskDecompositionAgent for a deterministic web/app coding workflow.

Parent task:
{json.dumps(parent_task.to_payload(), ensure_ascii=False, indent=2)}

Required transition:
{from_level.value} -> {to_level.value}

Deterministic readiness review:
{json.dumps(readiness_review.to_payload(), ensure_ascii=False, indent=2)}

Context package:
{context_package.assembled_context[:22000]}

Return JSON only.

Universal hard rules:
- Decompose exactly one level lower: {from_level.value} -> {to_level.value}.
- Every child task must have task_level="{to_level.value}".
- Do not skip levels.
- Do not retrieve more context.
- Do not assign execution agents.
- Child tasks must be concrete, bounded, non-overlapping, and web/app-specific.
- Use deterministic fields: layer, target_type, operation, target, files_to_edit, files_to_create, completion_checks.
- Preserve all parent requirements. Do not drop API, route, database, service, config, or test requirements mentioned by the parent.
- If frontend is not explicitly requested, do not add frontend tasks unless context proves the feature requires it.
- Database persistence order should be: schema/type -> repository -> service -> route -> registration -> tests.
- Use only evidence from the context package and parent task.
- When no project convention exists, create bounded contract tasks instead of inventing full framework wiring.

{extra_rules}
"""

    def _run(
        self,
        *,
        name: str,
        parent_task: TaskNode,
        to_level: TaskLevel,
        prompt: str,
    ) -> DecompositionResult:
        from_level = parent_task.task_level

        expected = NEXT_LOWER_TASK_LEVEL[from_level.value]
        if expected != to_level.value:
            raise ValueError(
                f"Invalid decomposition transition: {from_level.value} -> {to_level.value}"
            )

        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name=name,
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=DecompositionResult.strict_json_schema(),
        )

        parsed["parent_task_id"] = parent_task.task_id
        parsed["from_task_level"] = from_level.value
        parsed["to_task_level"] = to_level.value

        result = DecompositionResult.model_validate(parsed)

        fixed_children: list[ChildTaskDraft] = []
        for child in result.child_tasks:
            fixed_children.append(child.model_copy(update={"task_level": to_level}))

        return result.model_copy(update={"child_tasks": fixed_children})