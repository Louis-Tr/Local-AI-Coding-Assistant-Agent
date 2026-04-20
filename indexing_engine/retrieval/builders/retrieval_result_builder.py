"""Build final retrieval result objects."""

from __future__ import annotations

from ..models import (
    QueryIntent,
    RetrievedChunk,
    RetrievalCandidate,
    RetrievalQuery,
    RetrievalResult,
    RetrievalStats,
)


class RetrievalResultBuilder:
    def build(
        self,
        query: RetrievalQuery,
        intent: QueryIntent,
        candidates: list[RetrievalCandidate],
    ) -> RetrievalResult:
        chunks = [self._to_retrieved_chunk(candidate) for candidate in candidates]
        stats = self._build_stats(candidates)
        return RetrievalResult(
            query=query, intent=intent, candidates=chunks, stats=stats
        )

    def _build_stats(self, candidates: list[RetrievalCandidate]) -> RetrievalStats:
        lexical_hits = sum(1 for c in candidates if c.lexical_score > 0)
        vector_hits = sum(1 for c in candidates if c.vector_score > 0)
        summary_hits = sum(1 for c in candidates if c.summary_score > 0)
        graph_expanded = sum(1 for c in candidates if c.graph_score > 0)
        return RetrievalStats(
            lexical_hits=lexical_hits,
            vector_hits=vector_hits,
            summary_hits=summary_hits,
            graph_expanded=graph_expanded,
            returned=len(candidates),
        )

    def _to_retrieved_chunk(self, candidate: RetrievalCandidate) -> RetrievedChunk:
        return RetrievedChunk(
            id=candidate.id,
            file_path=candidate.file_path,
            symbol_id=candidate.symbol_id,
            chunk_type=candidate.source_type,
            text=candidate.text,
            score=candidate.final_score,
            reasons=list(candidate.reasons),
        )
