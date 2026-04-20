"""Central retrieval config."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class RetrievalConfig:
    lexical_top_k: int = 20
    vector_top_k: int = 20
    summary_top_k: int = 10
    graph_depth: int = 1
    lexical_weight: float = 0.35
    vector_weight: float = 0.35
    summary_weight: float = 0.10
    graph_weight: float = 0.20
    final_top_k: int = 20
