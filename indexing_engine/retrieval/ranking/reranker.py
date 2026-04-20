"""Apply code-aware reranking boosts."""

from __future__ import annotations

from ..models import RetrievalCandidate, RetrievalQuery


class Reranker:
    def rerank(
        self,
        candidates: list[RetrievalCandidate],
        query: RetrievalQuery,
        top_k: int,
    ) -> list[RetrievalCandidate]:
        for candidate in candidates:
            candidate.final_score += self._boost_exact_symbol_match(candidate, query)
            candidate.final_score += self._boost_path_match(candidate, query)
            candidate.final_score += self._boost_signature_match(candidate, query)

        candidates.sort(key=lambda item: item.final_score, reverse=True)
        return candidates[:top_k]

    def _boost_exact_symbol_match(
        self, candidate: RetrievalCandidate, query: RetrievalQuery
    ) -> float:
        symbol_name = str(candidate.metadata.get("symbol_name", ""))
        return (
            0.25
            if symbol_name and symbol_name.casefold() in query.normalized_text
            else 0.0
        )

    def _boost_path_match(
        self, candidate: RetrievalCandidate, query: RetrievalQuery
    ) -> float:
        return (
            0.20
            if candidate.file_path
            and candidate.file_path.casefold() in query.normalized_text
            else 0.0
        )

    def _boost_signature_match(
        self, candidate: RetrievalCandidate, query: RetrievalQuery
    ) -> float:
        signature = str(candidate.metadata.get("signature", ""))
        return (
            0.15
            if signature
            and any(keyword in signature.casefold() for keyword in query.keywords)
            else 0.0
        )
