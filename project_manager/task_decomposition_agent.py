from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from .contracts import (
    ChildTaskDraft,
    ContextPackage,
    DecompositionResult,
    NEXT_LOWER_SCOPE,
    ScopeLevel,
    TaskNode,
    UnitTaskCheckResult,
)
from .llm_utils import run_llm_json

logger = logging.getLogger(__name__)


@dataclass(slots=True, frozen=True)
class TaskDecompositionAgentConfig:
    model: str
    system_instruction: str = ""


@dataclass(slots=True)
class TaskDecompositionAgent:
    """
    Boundary:
    - Decomposes exactly one level lower.
    - Does not retrieve context.
    - Does not change scope upward.
    - Does not assign execution agents.
    """

    llm_client: Any
    config: TaskDecompositionAgentConfig

    def decompose_one_level(
        self,
        *,
        parent_task: TaskNode,
        context_package: ContextPackage,
        unit_check: UnitTaskCheckResult,
    ) -> DecompositionResult:
        from_scope = parent_task.scope
        next_scope_value = NEXT_LOWER_SCOPE[from_scope.value]
        if next_scope_value is None:
            raise ValueError("Cannot decompose below unit scope.")

        to_scope = ScopeLevel(next_scope_value)

        prompt = f"""
You are the TaskDecompositionAgent.

Parent task:
{json.dumps(parent_task.to_payload(), ensure_ascii=False, indent=2)}

Current scope:
{from_scope.value}

Required next lower scope:
{to_scope.value}

Failed unit-task rules:
{json.dumps(unit_check.to_payload(), ensure_ascii=False, indent=2)}

Context package:
{context_package.assembled_context[:20000]}

Return JSON only.

Hard rules:
- Decompose exactly one level lower: {from_scope.value} -> {to_scope.value}.
- Every child task must have scope="{to_scope.value}".
- Do not skip levels.
- Do not retrieve more context.
- Do not change scope upward.
- Do not create execution-agent assignments.
- Child tasks must be concrete, bounded, and non-overlapping.
- Use only evidence from the context package.
"""
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager_scoped.decompose.one_level",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=DecompositionResult.strict_json_schema(),
        )

        # Hard guardrails: force parent/from/to scopes.
        parsed["parent_task_id"] = parent_task.task_id
        parsed["from_scope"] = from_scope.value
        parsed["to_scope"] = to_scope.value

        result = DecompositionResult.model_validate(parsed)
        fixed_children: list[ChildTaskDraft] = [
            child.model_copy(update={"scope": to_scope}) for child in result.child_tasks
        ]
        return result.model_copy(update={"child_tasks": fixed_children})
