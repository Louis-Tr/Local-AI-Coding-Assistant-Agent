from __future__ import annotations

from dataclasses import replace

from ..models import ContextItem


class ChunkPacker:
    def pack(self, items: list[ContextItem]) -> list[ContextItem]:
        packed: list[ContextItem] = []
        for item in items:
            header = [
                f"[{item.item_type}]",
                f"file: {item.file_path}",
                f"symbol: {item.symbol_id or '-'}",
                f"source: {item.source}",
                f"score: {item.score:.4f}",
                "",
            ]
            new_text = "\n".join(header) + item.text
            packed.append(
                replace(item, text=new_text, token_count=max(1, len(new_text.split())))
            )
        return packed
