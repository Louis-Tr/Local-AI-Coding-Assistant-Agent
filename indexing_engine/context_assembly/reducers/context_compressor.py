from __future__ import annotations

from dataclasses import replace

from ..models import BudgetPlan, ContextItem
from ..utils.token_counter import TokenCounter
from ..utils.truncation import truncate_text


class ContextCompressor:
    def __init__(self, truncate_strategy: str = "tail") -> None:
        self._truncate_strategy = truncate_strategy
        self._token_counter = TokenCounter()

    def compress(
        self, items: list[ContextItem], budget_plan: BudgetPlan
    ) -> list[ContextItem]:
        total_budget = budget_plan.total_tokens - budget_plan.reserve_tokens
        kept = sorted(items, key=lambda i: (-i.score, i.item_type, i.id))

        while self._total_tokens(kept) > total_budget and kept:
            longest_idx = max(range(len(kept)), key=lambda idx: kept[idx].token_count)
            longest = kept[longest_idx]

            if longest.token_count <= 32:
                kept.pop(longest_idx)
                continue

            new_text = self._truncate_item(longest, max(16, longest.token_count // 2))
            new_token_count = self._token_counter.count(new_text)
            kept[longest_idx] = replace(
                longest, text=new_text, token_count=new_token_count
            )

        return kept

    def _truncate_item(self, item: ContextItem, max_tokens: int) -> str:
        return truncate_text(
            item.text, max_tokens=max_tokens, strategy=self._truncate_strategy
        )

    def _total_tokens(self, items: list[ContextItem]) -> int:
        return sum(item.token_count for item in items)
