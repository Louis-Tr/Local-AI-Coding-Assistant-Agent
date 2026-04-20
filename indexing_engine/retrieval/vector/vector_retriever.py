"""Vector retrieval adapter."""

from __future__ import annotations

from ..models import RetrievalCandidate, RetrievalQuery


class VectorRetriever:
    def __init__(self, vector_index, embedding_provider) -> None:
        self._vector_index = vector_index
        self._embedding_provider = embedding_provider

    def retrieve(self, query: RetrievalQuery, top_k: int) -> list[RetrievalCandidate]:
        query_embedding = self._embedding_provider.embed([query.normalized_text])[0]
        results = self._vector_index.search(query_embedding, limit=top_k)

        candidates = []

        for doc_id, score in results:
            hit = self._vector_index.get_document(doc_id)
            if hit is None:
                continue

            candidates.append(
                RetrievalCandidate(
                    id=hit.id,
                    source_type="vector",
                    file_path=hit.file_path,
                    symbol_id=hit.symbol_id,
                    text=hit.text,
                    lexical_score=0.0,
                    vector_score=float(score),
                    summary_score=0.0,
                    graph_score=0.0,
                    final_score=0.0,
                    metadata=hit.metadata,
                    reasons=["semantic match"],
                )
            )

        return candidates
