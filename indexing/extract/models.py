from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class SymbolKind(StrEnum):
    FUNCTION = "function"
    CLASS = "class"
    METHOD = "method"
    CONTRACT = "contract"
    ROUTE = "route"
    FIELD = "field"
    CONFIG = "config"


class ImportKind(StrEnum):
    MODULE = "module"
    NAMED = "named"
    DEFAULT = "default"
    NAMESPACE = "namespace"
    SIDE_EFFECT = "side_effect"
    UNKNOWN = "unknown"


class ContractKind(StrEnum):
    DTO = "dto"
    SCHEMA = "schema"
    CONFIG = "config"
    REQUEST = "request"
    RESPONSE = "response"
    EVENT_PAYLOAD = "event_payload"
    PLAIN_OBJECT = "plain_object"


@dataclass(frozen=True, slots=True)
class CodeSpan:
    start_line: int
    start_col: int | None
    end_line: int
    end_col: int | None
    content_hash: str | None = None


@dataclass(frozen=True, slots=True)
class ParameterFact:
    name: str
    type_text: str | None = None
    default_value_text: str | None = None
    is_required: bool = True


@dataclass(frozen=True, slots=True)
class SymbolFact:
    name: str
    kind: SymbolKind
    qualified_name: str
    span: CodeSpan
    signature_text: str | None = None
    return_type_text: str | None = None
    visibility: str | None = None
    is_async: bool = False
    parent_qualified_name: str | None = None
    decorators: tuple[str, ...] = ()
    parameters: tuple[ParameterFact, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ImportFact:
    module: str
    imported_name: str | None
    alias: str | None
    kind: ImportKind
    span: CodeSpan
    raw_text: str


@dataclass(frozen=True, slots=True)
class CallFact:
    caller_qualified_name: str | None
    callee_text: str
    span: CodeSpan
    raw_text: str | None = None


@dataclass(frozen=True, slots=True)
class RouteFact:
    method: str | None
    path: str
    handler_qualified_name: str | None
    span: CodeSpan
    framework: str | None = None
    raw_text: str | None = None




@dataclass(frozen=True, slots=True)
class RouteUsageFact:
    """Exact route/path usage found in source code, e.g. fetch("/users") or axios.get("/users").

    This is deterministic only when the path literal is visible in the source.
    method may be None when the HTTP method cannot be proven from the call expression.
    """

    path: str
    method: str | None
    caller_qualified_name: str | None
    span: CodeSpan
    framework: str | None = None
    raw_text: str | None = None

@dataclass(frozen=True, slots=True)
class ContractFieldFact:
    field_path: str
    field_name: str
    field_type: str | None
    is_required: bool = False
    default_value_text: str | None = None
    description: str | None = None


@dataclass(frozen=True, slots=True)
class ContractFact:
    name: str
    kind: ContractKind
    format: str
    span: CodeSpan
    fields: tuple[ContractFieldFact, ...] = ()
    canonical_shape_hash: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ExtractionStats:
    symbols: int = 0
    imports: int = 0
    calls: int = 0
    routes: int = 0
    contracts: int = 0
    fields: int = 0
    warnings: int = 0


@dataclass(frozen=True, slots=True)
class ExtractedFileFacts:
    file_path: str
    language: str | None
    content_hash: str
    symbols: tuple[SymbolFact, ...] = ()
    imports: tuple[ImportFact, ...] = ()
    calls: tuple[CallFact, ...] = ()
    routes: tuple[RouteFact, ...] = ()
    route_usages: tuple[RouteUsageFact, ...] = ()
    contracts: tuple[ContractFact, ...] = ()
    stats: ExtractionStats = ExtractionStats()
    warnings: tuple[str, ...] = ()
