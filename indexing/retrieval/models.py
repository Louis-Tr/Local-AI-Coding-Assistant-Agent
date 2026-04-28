from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

from indexing.storage.models import DependencyHitView, EdgeView, EntityView, TreeNodeView


@dataclass(frozen=True, slots=True)
class EntityRef:
    entity_id: str
    stable_key: str


@dataclass(frozen=True, slots=True)
class RetrievalRequest:
    query: str
    mode: str = "natural_language"
    seed_entity_keys: tuple[str, ...] = ()
    edge_types: tuple[str, ...] = ()
    max_results: int = 20
    max_depth: int = 2


@dataclass(frozen=True, slots=True)
class RetrievalHit:
    entity: EntityView
    score: float
    reason: str


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    request: RetrievalRequest
    hits: tuple[RetrievalHit, ...]
    expanded_entity_ids: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TraversalPolicy:
    edge_types: tuple[str, ...] = ()
    max_depth: int = 2
    include_reverse: bool = True
    max_nodes: int = 100


@dataclass(frozen=True, slots=True)
class ExpansionResult:
    entity_ids: tuple[str, ...]
    reasons: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProjectStructureResult:
    project_id: str | None
    nodes: tuple[TreeNodeView, ...]


@dataclass(frozen=True, slots=True)
class ModuleContextResult:
    module: EntityView
    structure: tuple[EntityView, ...]
    internal_edges: tuple[EdgeView, ...]
    outbound_dependencies: tuple[DependencyHitView, ...]
    inbound_usages: tuple[DependencyHitView, ...]


@dataclass(frozen=True, slots=True)
class FileContextResult:
    file: EntityView
    defined_objects: tuple[EntityView, ...]
    dependencies: tuple[DependencyHitView, ...]
    dependents: tuple[DependencyHitView, ...]
    internal_edges: tuple[EdgeView, ...]


@dataclass(frozen=True, slots=True)
class FunctionContextResult:
    function: EntityView
    owners: tuple[EntityView, ...]
    data_shapes: dict[str, Any]
    dependencies: tuple[DependencyHitView, ...]
    dependents: tuple[DependencyHitView, ...]
