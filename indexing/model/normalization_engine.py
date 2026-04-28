from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from indexing.extract.models import ContractKind, ExtractedFileFacts, ImportKind, SymbolKind
from indexing.scanner.models import FsNodeType, ScanResult

from .models import (
    CodeObjectDelta,
    CodeObjectType,
    EdgeType,
    ExternalPackageDelta,
    ExternalSymbolDelta,
    FunctionIODelta,
    ImportDelta,
    NormalizedIndexDelta,
    ObjectEdgeDelta,
    RouteDetailDelta,
    SchemaFieldDelta,
)
from .stable_key_service import StableKeyService

logger = logging.getLogger(__name__)


class NormalizationEngine:
    """Converts scan/extract facts into schema-ready deterministic rows.

    Rules:
    - only exact filesystem and extractor facts become core rows/edges
    - file_role/path category never creates semantic dependency edges
    - unresolved calls/imports are preserved as raw evidence, not fake edges
    """

    def __init__(self, key_service: StableKeyService | None = None) -> None:
        self.keys = key_service or StableKeyService()

    def normalize(self, scan_result: ScanResult, extracted_facts: list[ExtractedFileFacts]) -> NormalizedIndexDelta:
        logger.info("Normalization started fs_nodes=%s extracted=%s", len(scan_result.fs_nodes), len(extracted_facts))

        objects: list[CodeObjectDelta] = []
        packages: list[ExternalPackageDelta] = []
        external_symbols: list[ExternalSymbolDelta] = []
        imports: list[ImportDelta] = []
        edges: list[ObjectEdgeDelta] = []
        function_io: list[FunctionIODelta] = []
        schema_fields: list[SchemaFieldDelta] = []
        routes: list[RouteDetailDelta] = []
        warnings: list[str] = []

        fs_object_id_by_path: dict[str, str] = {}
        symbol_key_by_file_and_name: dict[tuple[str, str], str] = {}
        schema_id_by_file_and_name: dict[tuple[str, str], str] = {}
        import_alias_to_object_by_file_and_name: dict[tuple[str, str], str] = {}
        route_id_by_method_and_path: dict[tuple[str, str], str] = {}
        route_ids_by_path: dict[str, list[str]] = {}

        # Filesystem objects and contains edges.
        for node in scan_result.fs_nodes:
            object_type = CodeObjectType.DIRECTORY if node.node_type == FsNodeType.DIRECTORY else CodeObjectType.FILE
            stable_key = self.keys.fs_object_key(node.path)
            object_id = self.keys.object_id(stable_key)
            fs_object_id_by_path[node.path] = object_id
            objects.append(
                CodeObjectDelta(
                    object_id=object_id,
                    object_type=object_type,
                    name=node.name,
                    qualified_name=node.path,
                    stable_key=stable_key,
                    language=node.language,
                    file_path=node.path,
                    content_hash=node.content_hash,
                )
            )
            if node.parent_path is not None:
                parent_key = self.keys.fs_object_key(node.parent_path)
                parent_id = self.keys.object_id(parent_key)
                edges.append(
                    self._edge(parent_id, object_id, EdgeType.CONTAINS, "ast", node.path, None, None)
                )

        facts_by_path = {f.file_path: f for f in extracted_facts}

        # First pass: symbols and schemas.
        for facts in sorted(extracted_facts, key=lambda f: f.file_path):
            file_object_id = fs_object_id_by_path.get(facts.file_path)
            if not file_object_id:
                continue
            warnings.extend(facts.warnings)

            for symbol in facts.symbols:
                obj_type = self._object_type(symbol.kind)
                stable_key = self.keys.symbol_key(facts.file_path, str(obj_type), symbol.qualified_name, symbol.span.start_line)
                object_id = self.keys.object_id(stable_key)
                symbol_key_by_file_and_name[(facts.file_path, symbol.qualified_name)] = object_id
                symbol_key_by_file_and_name[(facts.file_path, symbol.name)] = object_id
                objects.append(
                    CodeObjectDelta(
                        object_id=object_id,
                        object_type=obj_type,
                        name=symbol.name,
                        qualified_name=symbol.qualified_name,
                        stable_key=stable_key,
                        language=facts.language,
                        file_path=facts.file_path,
                        span=symbol.span,
                        visibility=symbol.visibility or "unknown",
                        signature=symbol.signature_text,
                        signature_hash=self._hash(symbol.signature_text),
                        content_hash=symbol.span.content_hash,
                    )
                )
                edges.append(
                    self._edge(file_object_id, object_id, EdgeType.DEFINES, "ast", facts.file_path, symbol.span.start_line, symbol.span.start_col)
                )
                if symbol.parent_qualified_name:
                    parent_id = symbol_key_by_file_and_name.get((facts.file_path, symbol.parent_qualified_name))
                    if parent_id:
                        edges.append(
                            self._edge(parent_id, object_id, EdgeType.OWNS, "ast", facts.file_path, symbol.span.start_line, symbol.span.start_col)
                        )
                if obj_type in {CodeObjectType.FUNCTION, CodeObjectType.METHOD}:
                    input_raw = ", ".join(
                        f"{p.name}: {p.type_text or 'unknown'}" + (f"={p.default_value_text}" if p.default_value_text is not None else "")
                        for p in symbol.parameters
                    ) or None
                    function_io.append(
                        FunctionIODelta(
                            function_object_id=object_id,
                            input_raw=input_raw,
                            output_raw=symbol.return_type_text,
                            is_async=symbol.is_async,
                        )
                    )

            for contract in facts.contracts:
                stable_key = self.keys.schema_key(facts.file_path, contract.name, contract.format)
                object_id = self.keys.object_id(stable_key)
                schema_id_by_file_and_name[(facts.file_path, contract.name)] = object_id
                objects.append(
                    CodeObjectDelta(
                        object_id=object_id,
                        object_type=CodeObjectType.SCHEMA,
                        name=contract.name,
                        qualified_name=f"{facts.file_path}:{contract.name}",
                        stable_key=stable_key,
                        language=facts.language,
                        file_path=facts.file_path,
                        span=contract.span,
                        signature=contract.format,
                        signature_hash=contract.canonical_shape_hash,
                    )
                )
                edges.append(
                    self._edge(file_object_id, object_id, EdgeType.DEFINES, "schema_declaration", facts.file_path, contract.span.start_line, contract.span.start_col)
                )
                for field in contract.fields:
                    schema_fields.append(
                        SchemaFieldDelta(
                            field_id=self.keys.row_id("schema_field", object_id, field.field_path),
                            schema_object_id=object_id,
                            field_name=field.field_name,
                            field_type_raw=field.field_type or "unknown",
                            referenced_schema_object_id=None,
                            is_required=field.is_required,
                            default_value=field.default_value_text,
                            source_line=contract.span.start_line,
                            source_col=contract.span.start_col,
                        )
                    )

        # Build a project-wide route index before usage edges.
        # This allows frontend/client files to deterministically reference backend route objects
        # when they contain exact literal route strings like fetch("/sum") or axios.get("/sum").
        for facts in sorted(extracted_facts, key=lambda f: f.file_path):
            for route in facts.routes:
                method = (route.method or "ANY").upper()
                route_key = self.keys.route_key(facts.file_path, route.method, route.path)
                route_id = self.keys.object_id(route_key)
                route_id_by_method_and_path[(method, route.path)] = route_id
                route_ids_by_path.setdefault(route.path, []).append(route_id)

        # Second pass: imports, routes, calls, schema type edges.
        for facts in sorted(extracted_facts, key=lambda f: f.file_path):
            file_object_id = fs_object_id_by_path.get(facts.file_path)
            if not file_object_id:
                continue

            for imp in facts.imports:
                ecosystem = self._ecosystem(facts.language)
                import_specifier = imp.module.strip()
                internal_file_path = self._resolve_internal_import_path(import_specifier, facts.file_path, fs_object_id_by_path)

                if internal_file_path is not None:
                    target_file_id = fs_object_id_by_path[internal_file_path]
                    imported_object_id = target_file_id
                    if imp.imported_name:
                        imported_object_id = symbol_key_by_file_and_name.get((internal_file_path, imp.imported_name), target_file_id)
                        local_name = imp.alias or imp.imported_name
                        import_alias_to_object_by_file_and_name[(facts.file_path, local_name)] = imported_object_id
                    imports.append(
                        ImportDelta(
                            import_id=self.keys.row_id("import", file_object_id, import_specifier, imp.imported_name, imp.alias, imp.span.start_line, imp.span.start_col),
                            importer_file_object_id=file_object_id,
                            imported_object_id=imported_object_id,
                            import_specifier=import_specifier,
                            import_kind=self._import_kind(imp.kind),
                            imported_name=imp.imported_name,
                            local_name=imp.alias,
                            is_external=False,
                            is_resolved=True,
                            source_line=imp.span.start_line,
                            source_col=imp.span.start_col,
                            raw_text=imp.raw_text,
                            resolved_path=internal_file_path,
                        )
                    )
                    edges.append(
                        self._edge(file_object_id, imported_object_id, EdgeType.IMPORTS, "import", facts.file_path, imp.span.start_line, imp.span.start_col)
                    )
                    continue

                package_key = self.keys.external_package_key(ecosystem, import_specifier)
                package_id = self.keys.object_id(package_key)
                package_name = self._package_name(import_specifier, ecosystem)
                packages.append(
                    ExternalPackageDelta(
                        object_id=package_id,
                        ecosystem=ecosystem,
                        package_name=package_name,
                        package_path=import_specifier,
                        import_specifier=import_specifier,
                    )
                )
                objects.append(
                    CodeObjectDelta(
                        object_id=package_id,
                        object_type=CodeObjectType.EXTERNAL_PACKAGE,
                        name=package_name,
                        qualified_name=import_specifier,
                        stable_key=package_key,
                        language=facts.language,
                        is_external=True,
                    )
                )
                imports.append(
                    ImportDelta(
                        import_id=self.keys.row_id("import", file_object_id, import_specifier, imp.imported_name, imp.alias, imp.span.start_line, imp.span.start_col),
                        importer_file_object_id=file_object_id,
                        imported_object_id=package_id,
                        import_specifier=import_specifier,
                        import_kind=self._import_kind(imp.kind),
                        imported_name=imp.imported_name,
                        local_name=imp.alias,
                        is_external=True,
                        is_resolved=True,
                        source_line=imp.span.start_line,
                        source_col=imp.span.start_col,
                        raw_text=imp.raw_text,
                    )
                )
                edges.append(
                    self._edge(file_object_id, package_id, EdgeType.IMPORTS, "import", facts.file_path, imp.span.start_line, imp.span.source_col if False else imp.span.start_col)
                )
                if imp.imported_name:
                    symbol_key = self.keys.external_symbol_key(ecosystem, import_specifier, imp.imported_name, imp.alias)
                    symbol_id = self.keys.object_id(symbol_key)
                    local_name = imp.alias or imp.imported_name
                    import_alias_to_object_by_file_and_name[(facts.file_path, local_name)] = symbol_id
                    objects.append(
                        CodeObjectDelta(
                            object_id=symbol_id,
                            object_type=CodeObjectType.EXTERNAL_SYMBOL,
                            name=local_name,
                            qualified_name=f"{import_specifier}.{imp.imported_name}",
                            stable_key=symbol_key,
                            language=facts.language,
                            is_external=True,
                        )
                    )
                    external_symbols.append(
                        ExternalSymbolDelta(symbol_id, package_id, imp.imported_name, imp.imported_name, local_name)
                    )
                    edges.append(
                        self._edge(file_object_id, symbol_id, EdgeType.USES_EXTERNAL, "import", facts.file_path, imp.span.start_line, imp.span.start_col)
                    )

            for route in facts.routes:
                route_key = self.keys.route_key(facts.file_path, route.method, route.path)
                route_id = self.keys.object_id(route_key)
                handler_id = symbol_key_by_file_and_name.get((facts.file_path, route.handler_qualified_name or ""))
                objects.append(
                    CodeObjectDelta(
                        object_id=route_id,
                        object_type=CodeObjectType.ROUTE,
                        name=f"{route.method or 'ANY'} {route.path}",
                        qualified_name=f"{facts.file_path}:{route.method or 'ANY'}:{route.path}",
                        stable_key=route_key,
                        language=facts.language,
                        file_path=facts.file_path,
                        span=route.span,
                    )
                )
                edges.append(
                    self._edge(file_object_id, route_id, EdgeType.DEFINES, "route_registration", facts.file_path, route.span.start_line, route.span.start_col)
                )
                routes.append(RouteDetailDelta(route_id, route.path, route.method, handler_id, route.framework, file_object_id))
                if handler_id:
                    edges.append(
                        self._edge(route_id, handler_id, EdgeType.ROUTE_HANDLER, "route_registration", facts.file_path, route.span.start_line, route.span.start_col)
                    )

            for route_usage in facts.route_usages:
                route_id = self._resolve_consumed_route_id(
                    route_usage.method,
                    route_usage.path,
                    route_id_by_method_and_path,
                    route_ids_by_path,
                )
                if route_id is None:
                    warnings.append(
                        f"Unresolved route usage {facts.file_path}:{route_usage.span.start_line} path={route_usage.path!r} method={route_usage.method!r}"
                    )
                    continue

                source_id = (
                    symbol_key_by_file_and_name.get((facts.file_path, route_usage.caller_qualified_name or ""))
                    or file_object_id
                )
                edges.append(
                    self._edge(
                        source_id,
                        route_id,
                        EdgeType.CONSUMES_ROUTE,
                        "route_reference",
                        facts.file_path,
                        route_usage.span.start_line,
                        route_usage.span.start_col,
                    )
                )

            for call in facts.calls:
                caller_id = symbol_key_by_file_and_name.get((facts.file_path, call.caller_qualified_name or ""))
                callee_id = (
                    symbol_key_by_file_and_name.get((facts.file_path, call.callee_text))
                    or import_alias_to_object_by_file_and_name.get((facts.file_path, call.callee_text))
                )
                if caller_id and callee_id and caller_id != callee_id:
                    edges.append(
                        self._edge(caller_id, callee_id, EdgeType.CALLS, "call_expr", facts.file_path, call.span.start_line, call.span.start_col)
                    )

            for symbol in facts.symbols:
                function_id = symbol_key_by_file_and_name.get((facts.file_path, symbol.qualified_name))
                if not function_id:
                    continue
                if self._object_type(symbol.kind) not in {CodeObjectType.FUNCTION, CodeObjectType.METHOD}:
                    continue
                for param in symbol.parameters:
                    schema_id = schema_id_by_file_and_name.get((facts.file_path, param.type_text or ""))
                    if schema_id:
                        edges.append(self._edge(function_id, schema_id, EdgeType.INPUT_SCHEMA, "type_annotation", facts.file_path, symbol.span.start_line, symbol.span.start_col))
                output_schema_id = schema_id_by_file_and_name.get((facts.file_path, symbol.return_type_text or ""))
                if output_schema_id:
                    edges.append(self._edge(function_id, output_schema_id, EdgeType.OUTPUT_SCHEMA, "type_annotation", facts.file_path, symbol.span.start_line, symbol.span.start_col))

        delta = NormalizedIndexDelta(
            scan_result=scan_result,
            code_objects=tuple(_dedupe(objects, lambda o: o.object_id)),
            external_packages=tuple(_dedupe(packages, lambda p: p.object_id)),
            external_symbols=tuple(_dedupe(external_symbols, lambda s: s.object_id)),
            imports=tuple(_dedupe(imports, lambda i: i.import_id)),
            edges=tuple(_dedupe(edges, lambda e: e.edge_id)),
            function_io=tuple(_dedupe(function_io, lambda f: f.function_object_id)),
            schema_fields=tuple(_dedupe(schema_fields, lambda f: f.field_id)),
            routes=tuple(_dedupe(routes, lambda r: r.route_object_id)),
            warnings=tuple(warnings),
        )
        logger.info("Normalization completed objects=%s edges=%s imports=%s routes=%s schemas=%s warnings=%s", len(delta.code_objects), len(delta.edges), len(delta.imports), len(delta.routes), len(delta.schemas), len(delta.warnings))
        return delta

    def _object_type(self, kind: SymbolKind) -> CodeObjectType:
        return {
            SymbolKind.FUNCTION: CodeObjectType.FUNCTION,
            SymbolKind.CLASS: CodeObjectType.ENTITY,
            SymbolKind.METHOD: CodeObjectType.METHOD,
            SymbolKind.CONTRACT: CodeObjectType.SCHEMA,
            SymbolKind.ROUTE: CodeObjectType.ROUTE,
            SymbolKind.CONFIG: CodeObjectType.SCHEMA,
            SymbolKind.FIELD: CodeObjectType.SCHEMA,
        }.get(kind, CodeObjectType.ENTITY)

    def _ecosystem(self, language: str | None) -> str:
        return {
            "typescript": "npm",
            "javascript": "npm",
            "python": "pip",
            "java": "maven",
            "kotlin": "gradle",
            "rust": "cargo",
            "go": "go",
            "csharp": "dotnet",
            "ruby": "ruby",
            "php": "php",
        }.get(language or "", "unknown")

    def _resolve_internal_import_path(self, specifier: str, importer_file_path: str, fs_object_id_by_path: dict[str, str]) -> str | None:
        normalized = specifier.strip().replace('\\', '/')
        candidates: list[str] = []
        if normalized.startswith('.'):
            base = Path(importer_file_path).parent
            dot_count = len(normalized) - len(normalized.lstrip('.'))
            remainder = normalized[dot_count:].replace('.', '/')
            for _ in range(max(dot_count - 1, 0)):
                base = base.parent
            prefix = base.as_posix()
            candidates.append(f"{prefix}/{remainder}.py" if remainder else f"{prefix}/__init__.py")
            candidates.append(f"{prefix}/{remainder}/__init__.py" if remainder else f"{prefix}/__init__.py")
        else:
            module_path = normalized.replace('.', '/')
            candidates.extend([
                f"{module_path}.py",
                f"{module_path}/__init__.py",
                f"{module_path}.ts",
                f"{module_path}.tsx",
                f"{module_path}.js",
                f"{module_path}.jsx",
            ])
        for candidate in candidates:
            clean = candidate.strip('/')
            if clean in fs_object_id_by_path:
                return clean
        return None

    def _resolve_consumed_route_id(
        self,
        method: str | None,
        path: str,
        route_id_by_method_and_path: dict[tuple[str, str], str],
        route_ids_by_path: dict[str, list[str]],
    ) -> str | None:
        normalized_path = path.strip()
        if not normalized_path:
            return None

        if method:
            direct = route_id_by_method_and_path.get((method.upper(), normalized_path))
            if direct:
                return direct

        # If method is unknown, only create an exact deterministic edge when the path
        # maps to exactly one route in the indexed project.
        candidates = tuple(dict.fromkeys(route_ids_by_path.get(normalized_path, ())))
        if len(candidates) == 1:
            return candidates[0]

        return None

    def _package_name(self, specifier: str, ecosystem: str) -> str:
        if ecosystem == "npm":
            if specifier.startswith("@"):
                parts = specifier.split("/")
                return "/".join(parts[:2]) if len(parts) >= 2 else specifier
            return specifier.split("/", 1)[0]
        return specifier.split(".", 1)[0].split("/", 1)[0]

    def _import_kind(self, kind: ImportKind) -> str:
        mapping = {
            ImportKind.MODULE: "named",
            ImportKind.NAMED: "named",
            ImportKind.DEFAULT: "default",
            ImportKind.NAMESPACE: "namespace",
            ImportKind.SIDE_EFFECT: "side_effect",
            ImportKind.UNKNOWN: "unknown",
        }
        return mapping.get(kind, "unknown")

    def _edge(self, source_id: str, target_id: str, edge_type: EdgeType, evidence_kind: str, file_path: str | None, line: int | None, col: int | None) -> ObjectEdgeDelta:
        return ObjectEdgeDelta(
            edge_id=self.keys.edge_id(source_id, target_id, str(edge_type), f"{file_path}:{line}:{col}"),
            source_object_id=source_id,
            target_object_id=target_id,
            edge_type=edge_type,
            evidence_kind=evidence_kind,
            evidence_file_path=file_path,
            source_line=line,
            source_col=col,
            confidence="exact",
        )

    def _hash(self, value: str | None) -> str | None:
        if not value:
            return None
        return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _dedupe(items, key_fn):
    seen = set()
    out = []
    for item in items:
        key = key_fn(item)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out
