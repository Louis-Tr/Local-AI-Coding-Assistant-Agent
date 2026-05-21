from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .config import ProjectConfig
from .contracts import (
    AtomicDependencyInfo,
    AtomicDependencyPlan,
    ContextPackage,
    ExecutionReadyTask,
)
from .llm_utils import build_default_llm_client, run_llm_json


@dataclass(slots=True)
class AtomicDependencyPlanner:
    """
    Final dependency planner for execution-ready unit tasks.

    It respects explicit dependencies produced by decomposition, then lets the LLM infer
    additional file/export dependencies from task payloads and context summaries.
    """

    llm_client: Any
    config: Any

    @classmethod
    def build(
        cls,
        *,
        project_config: ProjectConfig,
        llm_client: Any | None = None,
    ) -> "AtomicDependencyPlanner":
        if llm_client is None:
            llm_client = build_default_llm_client(
                api_key=project_config.openai_api_key,
                default_model=project_config.context_agent.model,
                provider=project_config.default_llm_provider,
            )
        return cls(llm_client=llm_client, config=project_config.manager_agent)

    def plan(
        self,
        *,
        atomic_tasks: list[ExecutionReadyTask],
        context_by_task_id: dict[str, ContextPackage],
    ) -> AtomicDependencyPlan:
        task_payloads = [task.to_payload() for task in atomic_tasks]

        context_summaries = {
            task_id: {
                "sufficient": ctx.sufficient,
                "confidence": ctx.confidence,
                "missing_context": ctx.missing_context,
            }
            for task_id, ctx in context_by_task_id.items()
        }

        explicit_dependencies = {
            task.task_id: task.depends_on_task_ids
            for task in atomic_tasks
            if task.depends_on_task_ids
        }

        prompt = f"""
You are the AtomicDependencyPlanner.

Given execution-ready unit tasks, infer dependency order before code generation.

Unit tasks:
{json.dumps(task_payloads, ensure_ascii=False, indent=2)}

Explicit dependencies from decomposition:
{json.dumps(explicit_dependencies, ensure_ascii=False, indent=2)}

Context summaries:
{json.dumps(context_summaries, ensure_ascii=False, indent=2)}

Return JSON only.

Rules:
- Do not generate code.
- Respect every explicit depends_on_task_ids dependency from the unit task payloads.
- Determine requires_files, requires_exports, produces_files, produces_exports.
- Arrange ordered_task_ids in safe execution order.
- Later tasks must depend on earlier tasks if they import, call, reference, test, or register their outputs.
- Type/schema tasks usually come before repository.
- Repository usually comes before service.
- Service usually comes before route.
- Route usually comes before server registration.
- Tests usually come last.
- If a task requires an export/file that no existing or prior task can produce, put it in blocked_task_ids.
- Do not rely on original task order unless dependency order supports it.
"""
        parsed, _raw = run_llm_json(
            llm_client=self.llm_client,
            model=self.config.model,
            name="project_manager.unit_dependency_plan",
            system_context=self.config.system_instruction or "Return valid JSON only.",
            task_prompt=prompt,
            response_schema=AtomicDependencyPlan.strict_json_schema(),
        )

        plan = AtomicDependencyPlan.model_validate(parsed)
        return self._merge_explicit_dependencies(plan, atomic_tasks)

    def _merge_explicit_dependencies(
        self,
        plan: AtomicDependencyPlan,
        tasks: list[ExecutionReadyTask],
    ) -> AtomicDependencyPlan:
        known = {task.task_id for task in tasks}
        info_by_id = {
            info.task_id: info for info in plan.dependencies if info.task_id in known
        }

        merged_infos: list[AtomicDependencyInfo] = []
        for task in tasks:
            existing = info_by_id.get(task.task_id)
            explicit = [
                dep_id for dep_id in task.depends_on_task_ids if dep_id in known
            ]
            if existing is None:
                merged_infos.append(
                    AtomicDependencyInfo(
                        task_id=task.task_id,
                        depends_on_task_ids=explicit,
                        produces_files=task.files_to_create + task.files_to_edit,
                        reason="Explicit dependency metadata from decomposition.",
                    )
                )
                continue

            depends = list(dict.fromkeys([*existing.depends_on_task_ids, *explicit]))
            merged_infos.append(
                existing.model_copy(update={"depends_on_task_ids": depends})
            )

        explicit_order = self._topological_order(tasks, merged_infos)
        ordered: list[str] = []
        for task_id in plan.ordered_task_ids:
            if task_id in known and task_id not in ordered:
                ordered.append(task_id)
        for task_id in explicit_order:
            if task_id not in ordered:
                ordered.append(task_id)

        return plan.model_copy(
            update={
                "ordered_task_ids": ordered,
                "dependencies": merged_infos,
                "blocked_task_ids": [
                    task_id for task_id in plan.blocked_task_ids if task_id in known
                ],
                "blocked_reasons": [
                    item for item in plan.blocked_reasons if item.task_id in known
                ],
            }
        )

    def _topological_order(
        self,
        tasks: list[ExecutionReadyTask],
        infos: list[AtomicDependencyInfo],
    ) -> list[str]:
        known_order = {task.task_id: idx for idx, task in enumerate(tasks)}
        known = set(known_order)
        indegree = {task_id: 0 for task_id in known}
        outgoing = {task_id: set() for task_id in known}

        for info in infos:
            if info.task_id not in known:
                continue
            for dep_id in info.depends_on_task_ids:
                if dep_id in known:
                    indegree[info.task_id] += 1
                    outgoing[dep_id].add(info.task_id)

        ready = sorted(
            [task_id for task_id, degree in indegree.items() if degree == 0],
            key=known_order.get,
        )
        ordered: list[str] = []
        while ready:
            task_id = ready.pop(0)
            ordered.append(task_id)
            for child_id in sorted(outgoing[task_id], key=known_order.get):
                indegree[child_id] -= 1
                if indegree[child_id] == 0:
                    ready.append(child_id)

        if len(ordered) != len(tasks):
            return [task.task_id for task in tasks]
        return ordered
