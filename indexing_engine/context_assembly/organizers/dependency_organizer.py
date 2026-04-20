from __future__ import annotations

from ..models import ContextItem


class DependencyOrganizer:
    def organize(
        self, primary: list[ContextItem], neighbors: list[ContextItem]
    ) -> list[ContextItem]:
        if not primary:
            return neighbors

        primary_paths = [item.file_path for item in primary]
        primary_symbols = [item.symbol_id for item in primary if item.symbol_id]

        def sort_key(item: ContextItem):
            same_file = item.file_path in primary_paths
            same_symbol = item.symbol_id in primary_symbols if item.symbol_id else False
            return (not same_symbol, not same_file, -item.score, item.id)

        return sorted(neighbors, key=sort_key)
