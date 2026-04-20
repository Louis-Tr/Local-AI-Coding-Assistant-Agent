from __future__ import annotations

from dataclasses import replace

from ..models import ContextSection


class SectionPacker:
    def pack(self, sections: list[ContextSection]) -> list[ContextSection]:
        packed: list[ContextSection] = []

        for section in sections:
            name = section.name.replace("_", " ").title()
            items = []
            for item in section.items:
                text = f"## {name}\n\n{item.text}"
                items.append(
                    replace(item, text=text, token_count=max(1, len(text.split())))
                )

            packed.append(
                ContextSection(
                    name=section.name,
                    priority=section.priority,
                    items=items,
                    token_count=sum(item.token_count for item in items),
                )
            )

        return packed
