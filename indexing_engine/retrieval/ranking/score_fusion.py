"""Fuse scores across retrieval sources."""

from __future__ import annotations

from ..models import RetrievalCandidate


class ScoreFusion:
    def fuse(
        self, candidates: list[RetrievalCandidate], config
    ) -> list[RetrievalCandidate]:
        for candidate in candidates:
            metadata_boost = 0.05 if candidate.metadata.get("exact_match") else 0.0
            candidate.final_score = (
                candidate.lexical_score * config.lexical_weight
                + candidate.vector_score * config.vector_weight
                + candidate.summary_score * config.summary_weight
                + candidate.graph_score * config.graph_weight
                + metadata_boost
            )
        return candidates
