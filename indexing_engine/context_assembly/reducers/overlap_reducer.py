from __future__ import annotations

from ..models import ContextItem


class OverlapReducer:
    def reduce(self, items: list[ContextItem]) -> list[ContextItem]:
        kept: list[ContextItem] = []

        for item in sorted(items, key=lambda i: (-i.score, i.id)):
            item_words = set(item.text.split())
            should_keep = True

            for existing in kept:
                existing_words = set(existing.text.split())
                if not item_words or not existing_words:
                    continue
                overlap = len(item_words & existing_words) / max(
                    1, min(len(item_words), len(existing_words))
                )
                if overlap >= 0.8:
                    should_keep = False
                    break

            if should_keep:
                kept.append(item)

        return kept
