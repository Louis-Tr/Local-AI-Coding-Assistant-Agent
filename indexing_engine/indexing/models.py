"""
Data models for the index construction layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True, frozen=True)
class LexicalDocument:
    id: str
    file_path: str
    symbol_id: str | None
    title: str
    body: str
    tokens: list[str] = field(default_factory=list)
    fields: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True, frozen=True)
class VectorDocument:
    id: str
    file_path: str
    symbol_id: str | None
    text: str
    embedding: list[float] | None = None
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True, frozen=True)
class SummaryDocument:
    id: str
    file_path: str
    scope: str
    text: str


@dataclass(slots=True, frozen=True)
class GraphNode:
    id: str
    kind: str
    name: str
    file_path: str
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True, frozen=True)
class GraphEdge:
    source: str
    target: str
    kind: str
    weight: float = 1.0


@dataclass(slots=True, frozen=True)
class MetadataRecord:
    id: str
    file_path: str
    language: str
    symbol_kind: str | None
    tags: list[str] = field(default_factory=list)
    symbol_id: str | None = None


@dataclass(slots=True, frozen=True)
class IndexStats:
    lexical_count: int = 0
    vector_count: int = 0
    summary_count: int = 0
    graph_node_count: int = 0
    graph_edge_count: int = 0
    metadata_count: int = 0


@dataclass(slots=True, frozen=True)
class IndexBuildResult:
    manifest_path: str
    stats: IndexStats


@dataclass(slots=True, frozen=True)
class IndexInput:
    files: list[object] = field(default_factory=list)
