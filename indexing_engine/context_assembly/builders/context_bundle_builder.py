from __future__ import annotations

from ..models import AssemblyQuery, ContextBundle, ContextItem, ContextSection


class ContextBundleBuilder:
    def build(
        self,
        query: AssemblyQuery,
        intent: str,
        primary: list[ContextItem],
        neighbors: list[ContextItem],
        summaries: list[ContextItem],
        sections: list[ContextSection],
    ) -> ContextBundle:
        target_symbols = [item.symbol_id for item in primary if item.symbol_id]
        total_tokens = sum(item.token_count for item in primary + neighbors + summaries)

        return ContextBundle(
            query=query,
            intent=intent,
            target_symbols=target_symbols,
            primary_items=primary,
            neighbor_items=neighbors,
            summary_items=summaries,
            sections=sections,
            total_tokens=total_tokens,
        )
