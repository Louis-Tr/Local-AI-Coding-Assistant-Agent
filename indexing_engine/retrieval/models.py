"""Data models for the retrieval layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True, frozen=True)
class RetrievalQuery:
    raw_text: str
    normalized_text: str
    filters: dict[str, Any] = field(default_factory=dict)
    keywords: list[str] = field(default_factory=list)
    top_k: int = 20


@dataclass(slots=True, frozen=True)
class QueryIntent:
    name: str
    confidence: float


@dataclass(slots=True)
class RetrievalCandidate:
    id: str
    source_type: str
    file_path: str
    symbol_id: str | None
    text: str
    lexical_score: float = 0.0
    vector_score: float = 0.0
    summary_score: float = 0.0
    graph_score: float = 0.0
    final_score: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)


@dataclass(slots=True, frozen=True)
class RetrievedChunk:
    id: str
    file_path: str
    symbol_id: str | None
    chunk_type: str
    text: str
    score: float
    reasons: list[str] = field(default_factory=list)


@dataclass(slots=True, frozen=True)
class GraphExpansion:
    seed_id: str
    neighbor_ids: list[str] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True, frozen=True)
class RetrievalStats:
    lexical_hits: int = 0
    vector_hits: int = 0
    summary_hits: int = 0
    graph_expanded: int = 0
    returned: int = 0


@dataclass(slots=True, frozen=True)
class RetrievalResult:
    query: RetrievalQuery
    intent: QueryIntent
    candidates: list[RetrievedChunk] = field(default_factory=list)
    stats: RetrievalStats = field(default_factory=RetrievalStats)
