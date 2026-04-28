from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from indexing.extract.models import CodeSpan
from indexing.scanner.models import ScanResult


class CodeObjectType(StrEnum):
    PROJECT = "project"
    MODULE = "module"
    DIRECTORY = "directory"
    FILE = "file"
    ENTITY = "entity"
    FUNCTION = "function"
    METHOD = "method"
    SCHEMA = "schema"
    ROUTE = "route"
    COMPONENT = "component"
    EXTERNAL_PACKAGE = "external_package"
    EXTERNAL_SYMBOL = "external_symbol"


class EdgeType(StrEnum):
    OWNS = "owns"
    CONTAINS = "contains"
    DEFINES = "defines"
    CALLS = "calls"
    IMPORTS = "imports"
    USES_EXTERNAL = "uses_external"
    USES_SCHEMA = "uses_schema"
    INPUT_SCHEMA = "input_schema"
    OUTPUT_SCHEMA = "output_schema"
    INTERNAL_SCHEMA = "internal_schema"
    REFERENCES_TYPE = "references_type"
    INHERITS = "inherits"
    IMPLEMENTS = "implements"
    EXPORTS = "exports"
    REEXPORTS = "reexports"
    ROUTE_HANDLER = "route_handler"
    CONSUMES_ROUTE = "consumes_route"


@dataclass(frozen=True, slots=True)
class CodeObjectDelta:
    object_id: str
    object_type: CodeObjectType | str
    name: str
    stable_key: str
    qualified_name: str | None = None
    language: str | None = None
    file_path: str | None = None
    span: CodeSpan | None = None
    visibility: str | None = None
    is_exported: bool = False
    is_external: bool = False
    signature: str | None = None
    signature_hash: str | None = None
    content_hash: str | None = None


@dataclass(frozen=True, slots=True)
class ExternalPackageDelta:
    object_id: str
    ecosystem: str
    package_name: str
    import_specifier: str
    package_path: str | None = None
    version_requirement: str | None = None
    resolved_version: str | None = None


@dataclass(frozen=True, slots=True)
class ExternalSymbolDelta:
    object_id: str
    package_object_id: str
    symbol_name: str
    import_name: str | None = None
    local_name: str | None = None


@dataclass(frozen=True, slots=True)
class ImportDelta:
    import_id: str
    importer_file_object_id: str
    imported_object_id: str | None
    import_specifier: str
    import_kind: str
    imported_name: str | None = None
    local_name: str | None = None
    is_external: bool = False
    is_resolved: bool = False
    source_line: int | None = None
    source_col: int | None = None
    raw_text: str | None = None
    resolved_path: str | None = None


@dataclass(frozen=True, slots=True)
class ExportDelta:
    export_id: str
    exporter_file_object_id: str
    exported_object_id: str | None
    export_kind: str
    exported_name: str | None = None
    local_name: str | None = None
    source_specifier: str | None = None
    source_line: int | None = None
    source_col: int | None = None
    raw_text: str | None = None


@dataclass(frozen=True, slots=True)
class ObjectEdgeDelta:
    edge_id: str
    source_object_id: str
    target_object_id: str
    edge_type: EdgeType | str
    evidence_kind: str
    evidence_file_path: str | None = None
    source_line: int | None = None
    source_col: int | None = None
    confidence: str = "exact"


@dataclass(frozen=True, slots=True)
class FunctionIODelta:
    function_object_id: str
    input_schema_object_id: str | None = None
    output_schema_object_id: str | None = None
    input_raw: str | None = None
    output_raw: str | None = None
    is_async: bool = False
    throws_raw: str | None = None


@dataclass(frozen=True, slots=True)
class SchemaFieldDelta:
    field_id: str
    schema_object_id: str
    field_name: str
    field_type_raw: str
    referenced_schema_object_id: str | None = None
    is_required: bool | None = None
    default_value: str | None = None
    source_line: int | None = None
    source_col: int | None = None


@dataclass(frozen=True, slots=True)
class RouteDetailDelta:
    route_object_id: str
    route_path: str
    http_method: str | None = None
    handler_object_id: str | None = None
    framework: str | None = None
    source_file_object_id: str | None = None


@dataclass(frozen=True, slots=True)
class NormalizedIndexDelta:
    scan_result: ScanResult
    code_objects: tuple[CodeObjectDelta, ...] = ()
    external_packages: tuple[ExternalPackageDelta, ...] = ()
    external_symbols: tuple[ExternalSymbolDelta, ...] = ()
    imports: tuple[ImportDelta, ...] = ()
    exports: tuple[ExportDelta, ...] = ()
    edges: tuple[ObjectEdgeDelta, ...] = ()
    function_io: tuple[FunctionIODelta, ...] = ()
    schema_fields: tuple[SchemaFieldDelta, ...] = ()
    routes: tuple[RouteDetailDelta, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def functions(self) -> tuple[CodeObjectDelta, ...]:
        return tuple(o for o in self.code_objects if str(o.object_type) in {"function", "method"})

    @property
    def schemas(self) -> tuple[CodeObjectDelta, ...]:
        return tuple(o for o in self.code_objects if str(o.object_type) == "schema")
