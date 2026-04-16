from __future__ import annotations

from ..models import AssemblyPlan


class ContextPlanner:
    def plan(self, retrieval_result) -> AssemblyPlan:
        intent_name = getattr(getattr(retrieval_result, "intent", None), "name", None)
        if intent_name is None:
            intent_name = getattr(retrieval_result, "intent", "implementation")

        intent_name = str(intent_name).casefold()

        if "architecture" in intent_name:
            return AssemblyPlan(
                include_primary=True,
                include_neighbors=True,
                include_summaries=True,
                include_dependencies=True,
            )

        if "symbol" in intent_name or "file" in intent_name:
            return AssemblyPlan(
                include_primary=True,
                include_neighbors=True,
                include_summaries=False,
                include_dependencies=True,
            )

        if "bug" in intent_name or "trace" in intent_name:
            return AssemblyPlan(
                include_primary=True,
                include_neighbors=True,
                include_summaries=True,
                include_dependencies=True,
            )

        return AssemblyPlan()
