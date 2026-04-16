from __future__ import annotations

from ..models import ContextItem, ContextSection


class SectionOrganizer:
    def __init__(self, priorities: dict[str, int] | None = None) -> None:
        self._priorities = priorities or {
            "primary_code": 100,
            "related_dependencies": 80,
            "summaries": 60,
        }

    def organize(
        self,
        primary: list[ContextItem],
        neighbors: list[ContextItem],
        summaries: list[ContextItem],
    ) -> list[ContextSection]:
        sections: list[ContextSection] = []

        if primary:
            sections.append(
                ContextSection(
                    name="primary_code",
                    priority=self._priorities["primary_code"],
                    items=primary,
                    token_count=sum(item.token_count for item in primary),
                )
            )

        if neighbors:
            sections.append(
                ContextSection(
                    name="related_dependencies",
                    priority=self._priorities["related_dependencies"],
                    items=neighbors,
                    token_count=sum(item.token_count for item in neighbors),
                )
            )

        if summaries:
            sections.append(
                ContextSection(
                    name="summaries",
                    priority=self._priorities["summaries"],
                    items=summaries,
                    token_count=sum(item.token_count for item in summaries),
                )
            )

        return sorted(sections, key=lambda s: (-s.priority, s.name))
