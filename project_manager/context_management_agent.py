from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence
from uuid import uuid4

from .config import ProjectConfig
from .contracts import (
    AppLayer,
    ContextItem,
    ContextItemType,
    ContextPackage,
    ContextQualityReview,
    ContextRetrievalNeed,
    ContextRetrievalPlan,
    RetrievalScope,
    TargetType,
    TaskLevel,
    TaskNode,
)
from .llm_utils import build_default_llm_client, run_llm_json


@dataclass(slots=True)
class ContextManagementAgent:
    """
    Web/app deterministic context layer.

    Boundary:
    - LLM plans retrieval from task fields and project structure.
    - Index controller returns deterministic facts from the rewritten indexing system.
    - LLM only judges context sufficiency; it does not invent project facts.
    """

    llm_client: Any
    index_controller: Any
    config: Any
    max_retries: int = 1
    confidence_threshold: float = 0.70
    _index_ready: bool = field(default=False, init=False)

    @classmethod
    def build(
        cls,
        *,
        project_config: ProjectConfig,
        llm_client: Any | None = None,
        index_controller: Any | None = None,
    ) -> "ContextManagementAgent":
        if llm_client is None:
            llm_client = build_default_llm_client(
                api_key=project_config.openai_api_key,
                default_model=project_config.context_agent.model,
                provider=project_config.default_llm_provider,
            )
        if index_controller is None:
            index_controller = _build_index_controller(project_config)
        return cls(
            llm_client=llm_client,
            index_controller=index_controller,
            config=project_config.context_agent,
        )

    def gather_global_context(
        self,
        *,
        raw_user_request: str,
        context_goal: str = "classify request and identify affected web/app layers",
        max_tokens: int = 12000,
    ) -> ContextPackage:
        self._ensure_index()

        status = self._safe_call("get_index_status")
        structure = self._safe_call("get_project_structure")
        project_context = self._safe_call(
            "get_project_context", max_tokens=max_tokens // 2
        )

        items = [
            ContextItem(
                type=ContextItemType.SUMMARY,
                source_id="index.status",
                reason="global project index status",
                content=self._stringify(_to_payload(status), limit=5000),
                metadata={"context_goal": context_goal},
            ),
            ContextItem(
                type=ContextItemType.PROJECT,
                source_id="index.project_structure",
                reason="global project structure",
                content=self._stringify(_to_payload(structure), limit=9000),
            ),
        ]
        items.extend(
            self._units_to_items(project_context, reason="global project context")
        )

        plan = ContextRetrievalPlan(
            task_id="global",
            task_description=raw_user_request,
            task_level=TaskLevel.SYSTEM,
            reasoning_summary="Global project context for request analysis.",
            target_layers=[],
            target_types=[],
            max_tokens=max_tokens,
            needs=[
                ContextRetrievalNeed(
                    scope=RetrievalScope.PROJECT,
                    query=raw_user_request,
                    reason="global request classification",
                )
            ],
        )
        assembled = self._assemble_context(
            task_description=raw_user_request,
            task_level=TaskLevel.SYSTEM,
            plan=plan,
            items=items,
        )
        return ContextPackage(
            context_id=f"ctx_{uuid4().hex[:12]}",
            task_id="global",
            task_level=TaskLevel.SYSTEM,
            retrieval_plan=plan,
            context_items=items,
            assembled_context=assembled,
            missing_context=[],
            confidence=1.0,
            sufficient=True,
        )

    def get_global_context(self) -> ContextPackage:
        return self.gather_global_context(raw_user_request="global project context")

    def gather_context_for_task(
        self,
        *,
        task: TaskNode | None = None,
        task_id: str | None = None,
        task_description: str | None = None,
        task_level: TaskLevel | str | None = None,
        context_goal: str = "support deterministic routing, decomposition, or unit code generation",
    ) -> ContextPackage:
        self._ensure_index()

        if task is not None:
            task_id = task.task_id
            task_description = task.effective_instruction
            task_level = task.task_level
        if task_id is None or task_description is None or task_level is None:
            raise ValueError(
                "gather_context_for_task requires either task or task_id/task_description/task_level."
            )

        parsed_level = TaskLevel.parse(task_level)
        project_structure = self._get_project_structure_text()

        plan = self._plan_context(
            task=task,
            task_id=task_id,
            task_description=task_description,
            task_level=parsed_level,
            context_goal=context_goal,
            project_structure=project_structure,
        )

        last_review: ContextQualityReview | None = None
        context_items: list[ContextItem] = []
        assembled = ""

        for attempt in range(self.max_retries + 1):
            context_items = self._retrieve_plan(plan)
            assembled = self._assemble_context(
                task_description, parsed_level, plan, context_items
            )

            last_review = self._review_quality(
                task_description=task_description,
                task_level=parsed_level,
                plan=plan,
                assembled_context=assembled,
            )

            sufficient = (
                last_review.sufficient
                or last_review.confidence >= self.confidence_threshold
            )
            if sufficient:
                return self._package(
                    task_id=task_id,
                    task_level=parsed_level,
                    plan=plan,
                    items=context_items,
                    assembled=assembled,
                    review=last_review.model_copy(
                        update={"sufficient": True, "missing_context": []}
                    ),
                    sufficient=True,
                )

            if attempt >= self.max_retries or not last_review.retry_queries:
                break
            plan = self._expand_plan(plan, last_review)

        review = last_review or ContextQualityReview(
            confidence=0.0,
            sufficient=False,
            missing_context=["Context review did not run."],
        )
        return self._package(
            task_id=task_id,
            task_level=parsed_level,
            plan=plan,
            items=context_items,
            assembled=assembled,
            review=review,
            sufficient=False,
        )

    def _plan_context(
        self,
        *,
        task: TaskNode | None,
        task_id: str,
        task_description: str,
        task_level: TaskLevel,
        context_goal: str,
        project_structure: str,
    ) -> ContextRetrievalPlan:
        task_payload = (
            task.to_payload()
            if task is not None
            else {"task_description": task_description, "task_level": task_level.value}
        )
        prompt = f"""
You are the ContextManagementAgent retrieval planner for a deterministic web/app coding workflow.

Task id: {task_id}
Task level: {task_level.value}
Task payload:
{json.dumps(task_payload, ensure_ascii=False, indent=2)}

Context goal: {context_goal}

Project structure/index summary:
{project_structure[:12000]}

Return JSON only.

Rules:
- Do not decompose the task.
- Do not change task_level.
- Do not invent files, symbols, routes, schemas, tables, or packages.
- Prefer exact fields from the task: layer, target_type, operation, target.path, target.symbol, route_method, route_path, schema_name, table_name.
- Use target_layers, target_types, target_operations, target_paths, target_symbols, route_method, route_path, target_schemas, target_tables, and needs.
- For unit tasks, prioritize exact target file/context and nearby implementation patterns.
"""
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager.context.plan.webapp",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=ContextRetrievalPlan.strict_json_schema(),
        )
        parsed["task_id"] = task_id
        parsed["task_description"] = task_description
        parsed["task_level"] = task_level.value
        plan = ContextRetrievalPlan.model_validate(parsed)

        if task is not None:
            updates: dict[str, Any] = {}
            if task.layer != AppLayer.UNKNOWN and task.layer not in plan.target_layers:
                updates["target_layers"] = [*plan.target_layers, task.layer]
            if (
                task.target_type != TargetType.UNKNOWN
                and task.target_type not in plan.target_types
            ):
                updates["target_types"] = [*plan.target_types, task.target_type]
            if (
                task.operation.value != "none"
                and task.operation not in plan.target_operations
            ):
                updates["target_operations"] = [*plan.target_operations, task.operation]
            if task.target.path and task.target.path not in plan.target_paths:
                updates["target_paths"] = [*plan.target_paths, task.target.path]
            if task.target.symbol and task.target.symbol not in plan.target_symbols:
                updates["target_symbols"] = [*plan.target_symbols, task.target.symbol]
            if task.target.route_method and not plan.route_method:
                updates["route_method"] = task.target.route_method
            if task.target.route_path and not plan.route_path:
                updates["route_path"] = task.target.route_path
            if (
                task.target.schema_name
                and task.target.schema_name not in plan.target_schemas
            ):
                updates["target_schemas"] = [
                    *plan.target_schemas,
                    task.target.schema_name,
                ]
            if (
                task.target.table_name
                and task.target.table_name not in plan.target_tables
            ):
                updates["target_tables"] = [*plan.target_tables, task.target.table_name]
            if (
                task.target.package_name
                and task.target.package_name not in plan.target_packages
            ):
                updates["target_packages"] = [
                    *plan.target_packages,
                    task.target.package_name,
                ]
            if updates:
                plan = plan.model_copy(update=updates)

        if not any(
            [
                plan.target_layers,
                plan.target_types,
                plan.target_paths,
                plan.target_symbols,
                plan.route_path,
                plan.target_routes,
                plan.target_schemas,
                plan.target_tables,
                plan.target_packages,
                plan.needs,
            ]
        ):
            plan = plan.model_copy(
                update={
                    "reasoning_summary": "Fallback retrieval from task text.",
                    "needs": [
                        ContextRetrievalNeed(
                            scope=RetrievalScope.AUTO,
                            query=task_description,
                            reason="fallback task query",
                        )
                    ],
                }
            )
        return plan

    def _retrieve_plan(self, plan: ContextRetrievalPlan) -> list[ContextItem]:
        items: list[ContextItem] = []

        primary = self._retrieve_primary(plan)
        if primary is not None:
            items.extend(self._items_from_primary(primary))

        for need in sorted(plan.needs, key=lambda n: n.priority):
            raw = self._retrieve_need(need)
            items.extend(self._items_from_raw_need(need, raw))

        return _dedupe_context_items(items)

    def _retrieve_primary(self, plan: ContextRetrievalPlan) -> Any | None:
        get_agent_context = getattr(self.index_controller, "get_agent_context", None)
        if callable(get_agent_context):
            try:
                return get_agent_context(
                    task_description=plan.task_description,
                    task_level=plan.task_level.value,
                    layers=[x.value for x in plan.target_layers],
                    target_types=[x.value for x in plan.target_types],
                    target_paths=plan.target_paths,
                    target_symbols=plan.target_symbols,
                    route_method=plan.route_method,
                    route_path=plan.route_path,
                    target_routes=plan.target_routes,
                    target_schemas=plan.target_schemas,
                    target_tables=plan.target_tables,
                    target_packages=plan.target_packages,
                    max_tokens=plan.max_tokens,
                )
            except Exception as exc:
                return {"retrieval_error": str(exc), "source": "get_agent_context"}

        retrieve_context = getattr(self.index_controller, "retrieve_context", None)
        if not callable(retrieve_context):
            return None
        try:
            from indexing import ContextRetrievalRequest  # type: ignore

            request = ContextRetrievalRequest(
                task_description=plan.task_description,
                task_level=plan.task_level.value,
                layers=[x.value for x in plan.target_layers],
                target_types=[x.value for x in plan.target_types],
                operations=[x.value for x in plan.target_operations],
                target_paths=plan.target_paths,
                target_symbols=plan.target_symbols,
                route_method=plan.route_method,
                route_path=plan.route_path,
                target_routes=plan.target_routes,
                target_schemas=plan.target_schemas,
                target_tables=plan.target_tables,
                target_packages=plan.target_packages,
                include_dependencies=plan.include_dependencies,
                include_usages=plan.include_usages,
                dependency_depth=plan.dependency_depth,
                max_tokens=plan.max_tokens,
            )
            return retrieve_context(request)
        except Exception as exc:
            return {"retrieval_error": str(exc), "source": "retrieve_context"}

    def _retrieve_need(self, need: ContextRetrievalNeed) -> Any:
        idx = self.index_controller
        q = (
            need.path
            or need.symbol
            or need.route_path
            or need.schema_name
            or need.table_name
            or need.package_name
            or need.query
        )
        try:
            match need.scope:
                case RetrievalScope.PROJECT:
                    return _call_first(
                        idx,
                        [
                            ("get_project_context", {"max_tokens": 8000}),
                            ("get_project_structure", {}),
                        ],
                    )
                case RetrievalScope.LAYER:
                    return idx.get_layer_context(need.layer.value)
                case RetrievalScope.MODULE:
                    return idx.search_by_target(
                        layer=(
                            need.layer.value if need.layer != AppLayer.UNKNOWN else None
                        ),
                        target_type="module",
                        limit=20,
                    )
                case RetrievalScope.FILE:
                    return idx.get_file_context(q)
                case RetrievalScope.SYMBOL:
                    return (
                        idx.get_symbol_context(q)
                        if hasattr(idx, "get_symbol_context")
                        else idx.search_symbols(q)
                    )
                case RetrievalScope.ROUTE:
                    return idx.get_route_context(
                        need.route_path or q, route_method=need.route_method
                    )
                case RetrievalScope.SCHEMA:
                    return idx.get_schema_context(need.schema_name or q)
                case RetrievalScope.TABLE:
                    return idx.get_table_context(need.table_name or q)
                case RetrievalScope.COMPONENT:
                    return idx.search_by_target(
                        target_type="component", symbol=q, limit=20
                    )
                case RetrievalScope.TEST:
                    return idx.search_by_target(layer="test", limit=20)
                case RetrievalScope.CONFIG:
                    return idx.search_by_target(layer="config", limit=20)
                case RetrievalScope.PACKAGE:
                    return idx.search_by_target(
                        target_type="package",
                        package_name=need.package_name or q,
                        limit=20,
                    )
                case RetrievalScope.AUTO:
                    if hasattr(idx, "search_full_text"):
                        return idx.search_full_text(q)
                    if hasattr(idx, "search_symbols"):
                        return idx.search_symbols(q)
                    return _call_first(idx, [("get_project_structure", {})])
        except Exception as exc:
            return {"retrieval_error": str(exc), "need": need.to_payload()}

    def _items_from_raw_need(
        self, need: ContextRetrievalNeed, raw: Any
    ) -> list[ContextItem]:
        if raw is None:
            return []
        units = raw if isinstance(raw, list) else getattr(raw, "units", None)
        if units:
            return self._units_to_items(units, reason=need.reason)
        content = self._stringify(_to_payload(raw), limit=12000)
        if not content:
            return []
        return [
            ContextItem(
                type=self._item_type(need.scope),
                source_id=need.path
                or need.symbol
                or need.route_path
                or need.schema_name
                or need.table_name
                or need.package_name
                or need.query,
                layer=need.layer,
                target_type=need.target_type,
                path=need.path,
                symbol=need.symbol,
                route_method=need.route_method,
                route_path=need.route_path,
                schema_name=need.schema_name,
                table_name=need.table_name,
                package_name=need.package_name,
                reason=need.reason,
                content=content,
                metadata={
                    "scope": need.scope.value,
                    "priority": need.priority,
                    "max_depth": need.max_depth,
                    "include_dependencies": need.include_dependencies,
                    "include_usages": need.include_usages,
                },
            )
        ]

    def _items_from_primary(self, result: Any) -> list[ContextItem]:
        units = getattr(result, "units", None)
        if units is None and isinstance(result, dict):
            units = result.get("units")
        if units:
            return self._units_to_items(
                units, reason="primary index.retrieve_context unit"
            )
        return [
            ContextItem(
                type=ContextItemType.SUMMARY,
                source_id="index.retrieve_context",
                reason="primary context retrieval result",
                content=self._stringify(_to_payload(result), limit=16000),
            )
        ]

    def _units_to_items(self, units: Any, *, reason: str) -> list[ContextItem]:
        if units is None:
            return []
        items: list[ContextItem] = []
        for idx, unit in enumerate(units, start=1):
            if isinstance(unit, dict):
                node = unit.get("node") or {}
                metadata = unit.get("metadata") or {}
                content = unit.get("source_snippet") or unit.get("content") or ""
                path = unit.get("file_path") or unit.get("path") or node.get("path")
                source_id = (
                    node.get("stable_id") or unit.get("source_id") or f"unit_{idx}"
                )
                layer = _enum_or(
                    AppLayer,
                    node.get("layer") or metadata.get("layer"),
                    AppLayer.UNKNOWN,
                )
                target_type = _enum_or(
                    TargetType,
                    node.get("target_type") or metadata.get("target_type"),
                    None,
                )
                item_type = _context_type_from_target(target_type, node.get("kind"))
                items.append(
                    ContextItem(
                        type=item_type,
                        source_id=str(source_id),
                        layer=layer,
                        target_type=target_type,
                        path=path,
                        symbol=node.get("name") or metadata.get("symbol"),
                        route_method=node.get("route_method"),
                        route_path=node.get("route_path"),
                        schema_name=node.get("schema_name"),
                        table_name=node.get("table_name"),
                        package_name=node.get("package_name"),
                        reason=reason,
                        content=self._stringify(content or unit, limit=12000),
                        metadata=dict(metadata or {}),
                    )
                )
                continue

            node = getattr(unit, "node", None)
            metadata = getattr(unit, "metadata", None) or {}
            content = (
                getattr(unit, "source_snippet", None)
                or getattr(unit, "content", None)
                or ""
            )
            path = (
                getattr(unit, "file_path", None)
                or getattr(unit, "path", None)
                or getattr(node, "path", None)
            )
            source_id = (
                getattr(node, "stable_id", None)
                or getattr(unit, "source_id", None)
                or f"unit_{idx}"
            )
            layer = _enum_or(
                AppLayer,
                getattr(node, "layer", None) or metadata.get("layer"),
                AppLayer.UNKNOWN,
            )
            target_type = _enum_or(
                TargetType,
                getattr(node, "target_type", None) or metadata.get("target_type"),
                None,
            )
            item_type = _context_type_from_target(
                target_type, getattr(node, "kind", None)
            )
            items.append(
                ContextItem(
                    type=item_type,
                    source_id=str(source_id),
                    layer=layer,
                    target_type=target_type,
                    path=path,
                    symbol=getattr(node, "name", None) or metadata.get("symbol"),
                    route_method=getattr(node, "route_method", None),
                    route_path=getattr(node, "route_path", None),
                    schema_name=getattr(node, "schema_name", None),
                    table_name=getattr(node, "table_name", None),
                    package_name=getattr(node, "package_name", None),
                    reason=reason,
                    content=self._stringify(content or _to_payload(unit), limit=12000),
                    metadata=dict(metadata or {}),
                )
            )
        return items

    def _review_quality(
        self,
        *,
        task_description: str,
        task_level: TaskLevel,
        plan: ContextRetrievalPlan,
        assembled_context: str,
    ) -> ContextQualityReview:
        prompt = f"""
You are a strict context sufficiency judge for a deterministic web/app coding workflow.

Task level: {task_level.value}
Task: {task_description}

Retrieval plan:
{json.dumps(plan.to_payload(), ensure_ascii=False, indent=2)}

Retrieved context:
{assembled_context[:22000]}

Return JSON only.

Judge whether the context is enough to safely continue this workflow step.
- For system/feature decomposition, enough means project structure and relevant layer patterns are available.
- For unit code generation, enough means the target file or creation location is known, plus nearby pattern/dependencies when editing existing code.
- Do not mark insufficient just because the new route/function/schema/table does not exist yet.
- Mark insufficient when existing target files, dependencies, contracts, or registration patterns are missing.
"""
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager.context.review.webapp",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=ContextQualityReview.strict_json_schema(),
        )
        return ContextQualityReview.model_validate(parsed)

    def _expand_plan(
        self, plan: ContextRetrievalPlan, review: ContextQualityReview
    ) -> ContextRetrievalPlan:
        needs = list(plan.needs)
        seen = {
            (
                n.scope.value,
                n.query,
                n.path,
                n.symbol,
                n.route_path,
                n.schema_name,
                n.table_name,
                n.package_name,
            )
            for n in needs
        }
        for i, query in enumerate(review.retry_queries, start=1):
            key = (RetrievalScope.AUTO.value, query, None, None, None, None, None, None)
            if query and key not in seen:
                needs.append(
                    ContextRetrievalNeed(
                        scope=RetrievalScope.AUTO,
                        query=query,
                        reason="retry query from context quality review",
                        priority=100 + i,
                    )
                )
        return plan.model_copy(update={"needs": needs})

    def _ensure_index(self) -> None:
        if self._index_ready:
            return
        status_method = getattr(self.index_controller, "get_index_status", None)
        run_method = getattr(self.index_controller, "run_indexing", None)
        try:
            status = status_method() if callable(status_method) else None
            has_index = bool(getattr(status, "has_index", False)) or bool(
                isinstance(status, dict) and status.get("has_index")
            )
            if not has_index and callable(run_method):
                run_method()
        except Exception:
            if callable(run_method):
                run_method()
        self._index_ready = True

    def _get_project_structure_text(self) -> str:
        try:
            value = self._safe_call("get_project_structure")
            status = self._safe_call("get_index_status")
            return self._stringify(
                {"status": _to_payload(status), "structure": _to_payload(value)},
                limit=12000,
            )
        except Exception:
            return ""

    def _assemble_context(
        self,
        task_description: str,
        task_level: TaskLevel,
        plan: ContextRetrievalPlan,
        items: Sequence[ContextItem],
    ) -> str:
        parts = [
            "# Context Package",
            f"task_level: {task_level.value}",
            f"task: {task_description}",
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
                    f"### Item {idx}: {item.type.value} | {item.source_id}",
                    f"layer: {item.layer.value}",
                    f"target_type: {item.target_type.value if item.target_type else ''}",
                    f"path: {item.path or ''}",
                    f"symbol: {item.symbol or ''}",
                    f"route: {(item.route_method or '')} {(item.route_path or '')}".strip(),
                    f"schema: {item.schema_name or ''}",
                    f"table: {item.table_name or ''}",
                    f"reason: {item.reason}",
                    item.content,
                ]
            )
        return "\n".join(parts)

    def _package(
        self,
        *,
        task_id: str,
        task_level: TaskLevel,
        plan: ContextRetrievalPlan,
        items: list[ContextItem],
        assembled: str,
        review: ContextQualityReview,
        sufficient: bool,
    ) -> ContextPackage:
        return ContextPackage(
            context_id=f"ctx_{uuid4().hex[:12]}",
            task_id=task_id,
            task_level=task_level,
            retrieval_plan=plan,
            context_items=items,
            assembled_context=assembled,
            missing_context=review.missing_context,
            confidence=review.confidence,
            sufficient=sufficient,
            outside_scope_context_required=review.outside_scope_context_required,
        )

    def _item_type(self, scope: RetrievalScope) -> ContextItemType:
        return {
            RetrievalScope.PROJECT: ContextItemType.PROJECT,
            RetrievalScope.LAYER: ContextItemType.MODULE,
            RetrievalScope.MODULE: ContextItemType.MODULE,
            RetrievalScope.FILE: ContextItemType.FILE,
            RetrievalScope.SYMBOL: ContextItemType.SYMBOL,
            RetrievalScope.ROUTE: ContextItemType.ROUTE,
            RetrievalScope.SCHEMA: ContextItemType.SCHEMA,
            RetrievalScope.TABLE: ContextItemType.TABLE,
            RetrievalScope.COMPONENT: ContextItemType.COMPONENT,
            RetrievalScope.TEST: ContextItemType.TEST,
            RetrievalScope.CONFIG: ContextItemType.CONFIG,
            RetrievalScope.PACKAGE: ContextItemType.PACKAGE,
            RetrievalScope.AUTO: ContextItemType.SEARCH_RESULT,
        }[scope]

    def _safe_call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        method = getattr(self.index_controller, name, None)
        if not callable(method):
            return None
        try:
            return method(*args, **kwargs)
        except TypeError:
            return method(*args)

    def _stringify(self, value: Any, *, limit: int) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value[:limit]
        try:
            return json.dumps(value, ensure_ascii=False, indent=2, default=str)[:limit]
        except Exception:
            return str(value)[:limit]


def _build_index_controller(project_config: ProjectConfig) -> Any:
    try:
        from indexing import build_index_system  # type: ignore
    except Exception as exc:
        raise RuntimeError(
            "Could not import indexing.build_index_system. Put the rewritten indexing package on PYTHONPATH."
        ) from exc

    return build_index_system(
        repo_path=Path(project_config.indexing_config.repo_root),
        storage_path=Path(project_config.indexing_config.index_store_dir),
    )


def _call_first(obj: Any, calls: list[tuple[str, dict[str, Any]]]) -> Any:
    for name, kwargs in calls:
        method = getattr(obj, name, None)
        if callable(method):
            return method(**kwargs)
    raise AttributeError(f"None of these methods exist: {[name for name, _ in calls]}")


def _dedupe_context_items(items: Sequence[ContextItem]) -> list[ContextItem]:
    seen: set[tuple[str, str, str | None, str | None]] = set()
    result: list[ContextItem] = []
    for item in items:
        key = (item.type.value, item.source_id, item.path, item.symbol)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _to_payload(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return value.to_dict()
    if hasattr(value, "to_payload") and callable(value.to_payload):
        return value.to_payload()
    if isinstance(value, list):
        return [_to_payload(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_payload(v) for k, v in value.items()}
    return value


def _enum_or(enum_cls: Any, value: Any, default: Any) -> Any:
    if value is None or value == "":
        return default
    try:
        return enum_cls(str(value).strip().lower())
    except Exception:
        return default


def _context_type_from_target(
    target_type: TargetType | None, kind: str | None
) -> ContextItemType:
    if target_type is not None:
        mapping = {
            TargetType.ROUTE: ContextItemType.ROUTE,
            TargetType.HANDLER: ContextItemType.HANDLER,
            TargetType.SERVICE: ContextItemType.SERVICE,
            TargetType.REPOSITORY: ContextItemType.REPOSITORY,
            TargetType.SCHEMA: ContextItemType.SCHEMA,
            TargetType.DTO: ContextItemType.DTO,
            TargetType.TYPE: ContextItemType.TYPE,
            TargetType.COMPONENT: ContextItemType.COMPONENT,
            TargetType.PAGE: ContextItemType.PAGE,
            TargetType.SCREEN: ContextItemType.SCREEN,
            TargetType.HOOK: ContextItemType.HOOK,
            TargetType.STATE: ContextItemType.STATE,
            TargetType.API_CLIENT: ContextItemType.API_CLIENT,
            TargetType.MIGRATION: ContextItemType.MIGRATION,
            TargetType.TABLE: ContextItemType.TABLE,
            TargetType.TEST_CASE: ContextItemType.TEST,
            TargetType.CONFIG: ContextItemType.CONFIG,
            TargetType.REGISTRATION: ContextItemType.REGISTRATION,
            TargetType.PACKAGE: ContextItemType.PACKAGE,
            TargetType.FILE: ContextItemType.FILE,
            TargetType.MODULE: ContextItemType.MODULE,
            TargetType.SYMBOL: ContextItemType.SYMBOL,
        }
        if target_type in mapping:
            return mapping[target_type]
    if kind:
        try:
            return ContextItemType(kind)
        except Exception:
            pass
    return ContextItemType.SUMMARY
