"""
Optional early relation edge builder.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models import CallRecord, ImportRecord, InheritanceRecord


@dataclass(slots=True, frozen=True)
class RelationEdge:
    source: str
    target: str
    kind: str


class RelationBuilder:
    def build_import_edges(self, imports: list[ImportRecord]) -> list[RelationEdge]:
        return [
            RelationEdge(source=item.file_path, target=item.source, kind=item.kind)
            for item in imports
        ]

    def build_call_edges(self, calls: list[CallRecord]) -> list[RelationEdge]:
        return [
            RelationEdge(
                source=item.caller_symbol_id or item.file_path,
                target=item.callee_name,
                kind="calls",
            )
            for item in calls
        ]

    def build_inheritance_edges(
        self,
        inheritances: list[InheritanceRecord],
    ) -> list[RelationEdge]:
        return [
            RelationEdge(
                source=item.symbol_id,
                target=item.base_name,
                kind=item.relation_type,
            )
            for item in inheritances
        ]
