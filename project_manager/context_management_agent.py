from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Sequence

from .contracts import (
    ContextItem,
    ContextItemType,
    ContextPackage,
    ContextQualityReview,
    ContextRetrievalNeed,
    ContextRetrievalPlan,
    RetrievalScope,
    ScopeLevel,
)
from .llm_utils import run_llm_json

logger = logging.getLogger(__name__)


@dataclass(slots=True, frozen=True)
class ContextManagementAgentConfig:
    model: str
    system_instruction: str = ""
    confidence_threshold: float = 0.8
    max_retries: int = 2


@dataclass(slots=True)
class ContextManagementAgent:
    """
    Boundary:
    - Owns context retrieval and evidence quality.
    - Does not decide request scope.
    - Does not decompose tasks.
    - Does not invent relationships outside retrieved index evidence.
    """

    llm_client: Any
    index_engine: Any
    config: ContextManagementAgentConfig

    def gather_context_for_task(
        self,
        *,
        task_id: str,
        task_description: str,
        scope: ScopeLevel | str,
        context_goal: str = "support unit-task check and possible decomposition",
    ) -> ContextPackage:
        fixed_scope = scope if isinstance(scope, ScopeLevel) else ScopeLevel(str(scope))
        project_structure = self._get_project_structure_text()

        plan = self._plan_context(
            task_id=task_id,
            task_description=task_description,
            scope=fixed_scope,
            context_goal=context_goal,
            project_structure=project_structure,
        )

        last_review: ContextQualityReview | None = None
        context_items: list[ContextItem] = []
        assembled = ""

        for attempt in range(self.config.max_retries + 1):
            context_items = self._retrieve_plan(plan)
            assembled = self._assemble_context(
                task_description, fixed_scope, plan, context_items
            )
            last_review = self._review_quality(
                task_description=task_description,
                scope=fixed_scope,
                plan=plan,
                assembled_context=assembled,
            )

            if (
                last_review.sufficient
                and last_review.confidence >= self.config.confidence_threshold
            ):
                return ContextPackage(
                    task_id=task_id,
                    scope=fixed_scope,
                    retrieval_plan=plan,
                    context_items=context_items,
                    assembled_context=assembled,
                    missing_context=last_review.missing_context,
                    confidence=last_review.confidence,
                    sufficient=True,
                    outside_scope_context_required=last_review.outside_scope_context_required,
                )

            if attempt >= self.config.max_retries or not last_review.retry_queries:
                break

            plan = self._expand_plan(plan, last_review)

        review = last_review or ContextQualityReview(confidence=0, sufficient=False)
        return ContextPackage(
            task_id=task_id,
            scope=fixed_scope,
            retrieval_plan=plan,
            context_items=context_items,
            assembled_context=assembled,
            missing_context=review.missing_context,
            confidence=review.confidence,
            sufficient=False,
            outside_scope_context_required=review.outside_scope_context_required,
        )

    def _plan_context(
        self,
        *,
        task_id: str,
        task_description: str,
        scope: ScopeLevel,
        context_goal: str,
        project_structure: str,
    ) -> ContextRetrievalPlan:
        prompt = f"""
You are the ContextManagementAgent.

Fixed task scope chosen by user:
{scope.value}

Task:
{task_description}

Context goal:
{context_goal}

Project structure:
{project_structure[:12000]}

Return JSON only.

Rules:
- Do not change the task scope.
- Do not decompose the task.
- Do not invent files/functions.
- Prefer exact paths or names visible in project structure.
- Return minimal retrieval needs, but enough for safe task checking/decomposition.

JSON must match the provided schema.
"""
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager_scoped.context.plan",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=ContextRetrievalPlan.strict_json_schema(),
        )

        # Hard guardrail: force task_id and fixed scope from caller.
        parsed["task_id"] = task_id
        parsed["task_description"] = task_description
        parsed["fixed_task_scope"] = scope.value

        plan = ContextRetrievalPlan.model_validate(parsed)
        if not plan.needs:
            plan = ContextRetrievalPlan(
                task_id=task_id,
                task_description=task_description,
                fixed_task_scope=scope,
                reasoning_summary="Fallback retrieval need from task text.",
                needs=[
                    ContextRetrievalNeed(
                        scope=self._retrieval_scope_for_task_scope(scope),
                        query=task_description,
                        reason="fallback task query",
                    )
                ],
            )
        return plan

    def _review_quality(
        self,
        *,
        task_description: str,
        scope: ScopeLevel,
        plan: ContextRetrievalPlan,
        assembled_context: str,
    ) -> ContextQualityReview:
        prompt = f"""
You are a strict context sufficiency judge.

Fixed user-selected task scope:
{scope.value}

Task:
{task_description}

Retrieval plan:
{json.dumps(plan.to_payload(), ensure_ascii=False, indent=2)}

Retrieved context:
{assembled_context[:20000]}

Return JSON only.

Judge if the context is enough to:
- identify target area
- understand existing pattern
- know dependencies
- know input/output contracts
- support unit-task check or one-level decomposition

Important:
- If missing context is outside the fixed task scope, set outside_scope_context_required=true.
- Do not recommend changing/upgrading scope.
"""
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager_scoped.context.review",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=ContextQualityReview.strict_json_schema(),
        )
        return ContextQualityReview.model_validate(parsed)

    def _retrieve_plan(self, plan: ContextRetrievalPlan) -> list[ContextItem]:
        items: list[ContextItem] = []
        for need in sorted(plan.needs, key=lambda item: item.priority):
            raw = self._retrieve_single_need(need)
            items.append(
                ContextItem(
                    type=self._context_item_type(need.scope),
                    source_id=need.object_id or need.path or need.query,
                    path=need.path,
                    symbol=need.object_id,
                    reason=need.reason,
                    content=self._stringify(raw, limit=12000),
                    metadata={
                        "retrieval_scope": need.scope,
                        "priority": need.priority,
                        "max_depth": need.max_depth,
                        "include_inbound_usage": need.include_inbound_usage,
                    },
                )
            )
        return items

    def _retrieve_single_need(self, need: ContextRetrievalNeed) -> Any:
        if self.index_engine is None:
            return None

        query = need.path or need.object_id or need.query
        scope = need.scope.value if isinstance(need.scope, RetrievalScope) else need.scope

        for method_name in ("ask_context", "get_context_for_query", "assemble_context"):
            method = getattr(self.index_engine, method_name, None)
            if callable(method):
                for kwargs in (
                    {"query": query, "scope": scope, "max_depth": need.max_depth},
                    {"question": query, "scope": scope},
                    {"query": query},
                ):
                    try:
                        return method(**kwargs)
                    except TypeError:
                        continue

        retrieve = getattr(self.index_engine, "retrieve", None)
        if callable(retrieve):
            try:
                return retrieve(query, scope=scope)
            except TypeError:
                return retrieve(query)

        return None

    def _get_project_structure_text(self) -> str:
        for method_name in (
            "get_project_structure",
            "project_structure",
            "describe_project_structure",
        ):
            method = getattr(self.index_engine, method_name, None)
            if callable(method):
                return self._stringify(method(), limit=12000)
        return ""

    def _assemble_context(
        self,
        task_description: str,
        scope: ScopeLevel,
        plan: ContextRetrievalPlan,
        items: Sequence[ContextItem],
    ) -> str:
        parts = [
            "# Context Package",
            f"task: {task_description}",
            f"fixed_scope: {scope.value}",
            "",
            "## Retrieval Plan",
            json.dumps(plan.to_payload(), ensure_ascii=False, indent=2),
            "",
            "## Retrieved Items",
        ]
        for idx, item in enumerate(items, start=1):
            parts.extend(
                [
                    "",
                    f"### Item {idx}: {item.type} | {item.source_id}",
                    f"reason: {item.reason}",
                    item.content,
                ]
            )
        return "\n".join(parts)

    def _expand_plan(
        self, plan: ContextRetrievalPlan, review: ContextQualityReview
    ) -> ContextRetrievalPlan:
        needs = list(plan.needs)
        seen = {
            (need.scope.value, need.query, need.path, need.object_id) for need in needs
        }
        for i, query in enumerate(review.retry_queries, start=1):
            key = ("auto", query, None, None)
            if query and key not in seen:
                needs.append(
                    ContextRetrievalNeed(
                        scope=RetrievalScope.AUTO,
                        query=query,
                        reason="retry query from context quality review",
                        priority=100 + i,
                    )
                )
                seen.add(key)
        return plan.model_copy(update={"needs": needs})

    def _retrieval_scope_for_task_scope(self, scope: ScopeLevel) -> RetrievalScope:
        return {
            ScopeLevel.SYSTEM: RetrievalScope.PROJECT,
            ScopeLevel.FEATURE: RetrievalScope.MODULE,
            ScopeLevel.MODULE: RetrievalScope.MODULE,
            ScopeLevel.FILE: RetrievalScope.FILE,
            ScopeLevel.UNIT: RetrievalScope.FUNCTION,
        }[scope]

    def _context_item_type(self, scope: RetrievalScope) -> ContextItemType:
        return {
            RetrievalScope.PROJECT: ContextItemType.PROJECT,
            RetrievalScope.MODULE: ContextItemType.MODULE,
            RetrievalScope.FILE: ContextItemType.FILE,
            RetrievalScope.FUNCTION: ContextItemType.FUNCTION,
            RetrievalScope.AUTO: ContextItemType.SUMMARY,
        }[scope]

    def _stringify(self, value: Any, *, limit: int) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value[:limit]
        try:
            return json.dumps(value, ensure_ascii=False, indent=2, default=str)[:limit]
        except Exception:
            return str(value)[:limit]
