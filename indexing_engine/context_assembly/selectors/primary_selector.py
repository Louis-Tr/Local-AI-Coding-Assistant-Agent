from __future__ import annotations

from ..models import ContextItem


def _candidate_to_item(candidate, item_type: str, source: str) -> ContextItem:
    reasons = list(getattr(candidate, "reasons", []) or [])
    text = getattr(candidate, "text", "")
    token_count = max(1, len(text.split()))
    return ContextItem(
        id=str(getattr(candidate, "id", "")),
        file_path=str(getattr(candidate, "file_path", "")),
        symbol_id=getattr(candidate, "symbol_id", None),
        item_type=item_type,
        text=text,
        score=float(
            getattr(candidate, "final_score", getattr(candidate, "score", 0.0)) or 0.0
        ),
        source=source,
        token_count=token_count,
        reasons=reasons,
        metadata=dict(getattr(candidate, "metadata", {}) or {}),
    )


class PrimarySelector:
    def select(self, retrieval_result, budget_plan) -> list[ContextItem]:
        out: list[ContextItem] = []
        budget = budget_plan.primary_tokens
        for candidate in getattr(retrieval_result, "candidates", []):
            source_type = str(getattr(candidate, "source_type", ""))
            if source_type == "summary":
                continue
            item = _candidate_to_item(candidate, "primary", source_type or "retrieval")
            if item.token_count <= budget:
                out.append(item)
                budget -= item.token_count
        return out
