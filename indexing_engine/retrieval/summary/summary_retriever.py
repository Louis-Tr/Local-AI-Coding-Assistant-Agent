"""Summary retrieval adapter."""

from __future__ import annotations

from ..models import RetrievalCandidate, RetrievalQuery


class SummaryRetriever:
    def __init__(self, summary_index) -> None:
        self._summary_index = summary_index

    def retrieve(self, query: RetrievalQuery, top_k: int) -> list[RetrievalCandidate]:
        results = self._summary_index.search(query.normalized_text, limit=top_k)
        candidates = []

        for doc_id, score in results:
            hit = self._summary_index.get_document(doc_id)
            if hit is None:
                continue

            candidates.append(
                RetrievalCandidate(
                    id=hit.id,
                    source_type="summary",
                    file_path=hit.file_path,
                    symbol_id=None,
                    text=hit.text,
                    lexical_score=0.0,
                    vector_score=0.0,
                    summary_score=float(score),
                    graph_score=0.0,
                    final_score=0.0,
                    metadata={
                        "scope": hit.scope,
                    },
                    reasons=["summary match"],
                )
            )

        return candidates
