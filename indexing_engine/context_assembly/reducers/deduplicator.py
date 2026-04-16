from __future__ import annotations

from ..models import ContextItem


class Deduplicator:
    def deduplicate(self, items: list[ContextItem]) -> list[ContextItem]:
        seen: set[tuple[str, str]] = set()
        out: list[ContextItem] = []

        for item in items:
            key = (item.id, item.text)
            if key in seen:
                continue
            seen.add(key)
            out.append(item)

        return out
