from __future__ import annotations

from ..models import AssemblyPlan, AssemblyQuery, BudgetPlan


class BudgetPlanner:
    def plan(self, query: AssemblyQuery, assembly_plan: AssemblyPlan) -> BudgetPlan:
        total = query.target_token_budget
        reserve = max(256, int(total * 0.10))
        usable = max(0, total - reserve)

        if assembly_plan.include_summaries and assembly_plan.include_neighbors:
            primary = int(usable * 0.5)
            neighbors = int(usable * 0.3)
            summaries = usable - primary - neighbors
        elif assembly_plan.include_neighbors:
            primary = int(usable * 0.65)
            neighbors = usable - primary
            summaries = 0
        else:
            primary = usable
            neighbors = 0
            summaries = 0

        return BudgetPlan(
            total_tokens=total,
            primary_tokens=primary,
            neighbor_tokens=neighbors,
            summary_tokens=summaries,
            reserve_tokens=reserve,
        )
