from __future__ import annotations

import re

from .contracts import (
    ContextPackage,
    NEXT_LOWER_SCOPE,
    ScopeLevel,
    TaskNode,
    UnitRuleId,
    UnitTaskCheckResult,
)


class UnitTaskRuleEngine:
    """
    Deterministic rule engine.

    LLM is not used here. The rules are intentionally inspectable and stable.
    """

    MULTI_ACTION_TOKENS = (
        " and ",
        " then ",
        " also ",
        " plus ",
        " as well as ",
        ",",
        ";",
    )
    ARCHITECTURE_TOKENS = (
        "decide architecture",
        "redesign architecture",
        "choose where",
        "figure out where",
        "as needed",
        "wherever needed",
        "entire system",
    )
    COORDINATION_TOKENS = (
        "frontend and backend",
        "backend and frontend",
        "database and api",
        "infra and code",
        "deploy and implement",
    )
    IO_TOKENS = (
        "input",
        "output",
        "return",
        "response",
        "request",
        "param",
        "schema",
        "contract",
        "expected",
    )
    COMPLETION_TOKENS = (
        "test",
        "verify",
        "returns",
        "should",
        "acceptance",
        "completion",
        "done when",
    )

    def check(
        self, *, task: TaskNode, context_package: ContextPackage | None = None
    ) -> UnitTaskCheckResult:
        text = f"{task.optimized_description or task.task_description} {task.expected_output}".strip()
        lowered = text.lower()
        failed: list[UnitRuleId] = []

        if not self._has_one_clear_target(task, lowered):
            failed.append(UnitRuleId.ONE_CLEAR_TARGET)

        if not self._has_one_clear_action(lowered):
            failed.append(UnitRuleId.ONE_CLEAR_ACTION)

        if not self._has_bounded_code_area(task, context_package):
            failed.append(UnitRuleId.BOUNDED_CODE_AREA)

        if not any(token in lowered for token in self.IO_TOKENS):
            failed.append(UnitRuleId.CLEAR_INPUT_OUTPUT)

        if not any(token in lowered for token in self.COMPLETION_TOKENS):
            failed.append(UnitRuleId.CLEAR_COMPLETION_CONDITION)

        if any(token in lowered for token in self.ARCHITECTURE_TOKENS):
            failed.append(UnitRuleId.NO_UNRESOLVED_ARCHITECTURE)

        if any(token in lowered for token in self.COORDINATION_TOKENS):
            failed.append(UnitRuleId.ONE_AGENT_NO_COORDINATION)

        is_unit = not failed and task.scope == ScopeLevel.UNIT
        lower = NEXT_LOWER_SCOPE[task.scope]
        blocked = bool(failed and lower is None)

        return UnitTaskCheckResult(
            task_id=task.task_id,
            is_unit_task=is_unit,
            needs_decomposition=bool(failed and lower is not None),
            blocked=blocked,
            failed_rules=failed,
            reason=(
                "Task satisfies all unit-task rules."
                if is_unit
                else self._reason(failed, task.scope)
            ),
            recommended_next_scope=ScopeLevel(lower) if lower else None,
        )

    def _has_one_clear_target(self, task: TaskNode, lowered: str) -> bool:
        if task.target.name or task.target.path or task.target.symbol:
            return True
        # Route/function/file names are concrete enough.
        if re.search(r"\b(GET|POST|PUT|PATCH|DELETE)\s+/", lowered, re.I):
            return True
        if re.search(r"[\w./-]+\.(ts|tsx|js|jsx|py|java|go|rs)$", lowered):
            return True
        return bool(
            re.search(r"\b(function|class|file|route|handler|schema|test)\b", lowered)
        )

    def _has_one_clear_action(self, lowered: str) -> bool:
        action_count = len(
            re.findall(
                r"\b(add|update|remove|rename|refactor|test|validate|implement|fix|register)\b",
                lowered,
            )
        )
        if action_count == 0:
            return False
        if action_count > 1 and any(
            token in lowered for token in self.MULTI_ACTION_TOKENS
        ):
            return False
        return True

    def _has_bounded_code_area(
        self, task: TaskNode, context_package: ContextPackage | None
    ) -> bool:
        if task.target.path or task.target.symbol:
            return True
        if task.scope == ScopeLevel.UNIT:
            return False
        return False

    def _reason(self, failed: list[UnitRuleId], scope: ScopeLevel) -> str:
        names = ", ".join(rule.value for rule in failed) or "unknown"
        return f"Task is not execution-ready at scope '{scope.value}'. Failed rules: {names}."
