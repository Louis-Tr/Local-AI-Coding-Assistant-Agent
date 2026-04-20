"""Lexical retrieval adapter."""

from __future__ import annotations

from ..models import RetrievalCandidate, RetrievalQuery


class LexicalRetriever:
    def __init__(self, lexical_index) -> None:
        self._lexical_index = lexical_index

    def retrieve(self, query: RetrievalQuery, top_k: int) -> list[RetrievalCandidate]:
        results = self._lexical_index.search(query.normalized_text, limit=top_k)
        candidates = []

        for doc_id, score in results:
            hit = self._lexical_index.get_document(doc_id)
            if hit is None:
                continue

            candidates.append(
                RetrievalCandidate(
                    id=hit.id,
                    source_type="lexical",
                    file_path=hit.file_path,
                    symbol_id=hit.symbol_id,
                    text=hit.body,
                    lexical_score=float(score),
                    vector_score=0.0,
                    summary_score=0.0,
                    graph_score=0.0,
                    final_score=0.0,
                    metadata=hit.fields,
                    reasons=["lexical match"],
                )
            )

        return candidates
