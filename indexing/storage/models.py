from __future__ import annotations

from dataclasses import dataclass

from indexing.scanner.models import FsNodeSnapshot


@dataclass(frozen=True, slots=True)
class SnapshotReadModel:
    nodes_by_path: dict[str, FsNodeSnapshot]

    @property
    def files_by_path(self) -> dict[str, FsNodeSnapshot]:
        return {p: n for p, n in self.nodes_by_path.items() if str(n.node_type) == "file"}


@dataclass(frozen=True, slots=True)
class EntityView:
    id: str
    stable_key: str
    entity_type: str
    display_name: str
    description: str | None = None
    purpose_summary: str | None = None
    file_path: str | None = None
    start_line: int | None = None
    end_line: int | None = None


@dataclass(frozen=True, slots=True)
class EdgeView:
    id: str
    from_entity_id: str
    to_entity_id: str
    edge_type: str
    description: str | None = None
    evidence_ref: str | None = None
    confidence: str | None = None


@dataclass(frozen=True, slots=True)
class TreeNodeView:
    id: str
    parent_id: str | None
    node_type: str
    name: str
    canonical_key: str
    description: str | None = None


@dataclass(frozen=True, slots=True)
class DependencyHitView:
    depth: int
    edge: EdgeView
    source: EntityView
    target: EntityView
    direction: str
    reason: str
