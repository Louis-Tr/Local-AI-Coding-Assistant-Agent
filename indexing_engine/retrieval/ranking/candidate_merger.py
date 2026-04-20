"""Merge candidates from different sources."""

from __future__ import annotations

from ..models import RetrievalCandidate


class CandidateMerger:
    def merge(
        self,
        lexical: list[RetrievalCandidate],
        vector: list[RetrievalCandidate],
        summary: list[RetrievalCandidate],
        graph: list[RetrievalCandidate],
    ) -> list[RetrievalCandidate]:
        merged: dict[str, RetrievalCandidate] = {}

        for candidate in [*lexical, *vector, *summary, *graph]:
            key = (
                candidate.id
                or f"{candidate.file_path}:{candidate.symbol_id}:{candidate.source_type}"
            )
            existing = merged.get(key)
            if existing is None:
                merged[key] = candidate
                continue

            existing.lexical_score = max(
                existing.lexical_score, candidate.lexical_score
            )
            existing.vector_score = max(existing.vector_score, candidate.vector_score)
            existing.summary_score = max(
                existing.summary_score, candidate.summary_score
            )
            existing.graph_score = max(existing.graph_score, candidate.graph_score)
            existing.final_score = max(existing.final_score, candidate.final_score)
            for reason in candidate.reasons:
                if reason not in existing.reasons:
                    existing.reasons.append(reason)
            for k, v in candidate.metadata.items():
                existing.metadata.setdefault(k, v)
            if len(candidate.text) > len(existing.text):
                existing.text = candidate.text
        return list(merged.values())
