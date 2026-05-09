from __future__ import annotations

import ast
import json
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import AppLayer, DependencyEdge, EdgeType, IndexNode, Operation, TargetType
from .scanner import ScannedFile

_IDENTIFIER = r"[A-Za-z_$][\w$]*"


@dataclass(slots=True)
class ExtractedFile:
    file: ScannedFile
    nodes: list[IndexNode]
    containment: list[tuple[str, str]]
    dependency_edges: list[DependencyEdge]
    imports: list[str] = field(default_factory=list)
    unresolved_calls: list[tuple[str, str, str]] = field(default_factory=list)


def stable_id(kind: str, value: str) -> str:
    return f"{kind}:{value}"


def symbol_stable_id(kind: str, path: str, qualified_name: str) -> str:
    return stable_id(kind, f"{path}::{qualified_name}")


def external_package_id(name: str) -> str:
    return stable_id("external_package", name)


def estimate_end_line(lines: list[str], start_line: int, indent: int) -> int:
    end = start_line
    brace_balance = 0
    for i in range(start_line - 1, len(lines)):
        line = lines[i]
        brace_balance += line.count("{") - line.count("}")
        if not line.strip():
            end = i + 1
            continue
        current_indent = len(line) - len(line.lstrip())
        if i + 1 > start_line and brace_balance <= 0 and current_indent <= indent:
            break
        end = i + 1
    return end


def snippet(lines: list[str], start: int | None, end: int | None) -> str:
    if start is None:
        return ""
    e = end or start
    return "\n".join(lines[max(start - 1, 0): e])


def normalize_path(path: str) -> str:
    return path.replace("\\", "/").strip("/")


def path_parts(path: str) -> set[str]:
    return {part.lower() for part in normalize_path(path).split("/") if part}


def classify_layer(path: str, language: str | None = None) -> str:
    p = normalize_path(path).lower()
    parts = path_parts(p)
    name = Path(p).name

    if (
        "test" in parts
        or "tests" in parts
        or "__tests__" in parts
        or name.endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx", ".test.js", ".spec.js", ".py"))
        and ("test" in name or "spec" in name)
    ):
        return AppLayer.TEST.value

    if "migration" in parts or "migrations" in parts or name.endswith(".sql") or name.endswith(".prisma"):
        return AppLayer.DATABASE.value

    if (
        ".github" in parts
        or "terraform" in parts
        or "infra" in parts
        or "infrastructure" in parts
        or name in {"dockerfile", "docker-compose.yml", "docker-compose.yaml"}
    ):
        return AppLayer.INFRA.value

    if (
        name in {"package.json", "tsconfig.json", "vite.config.ts", "next.config.js", "next.config.ts"}
        or name.endswith((".config.ts", ".config.js", ".config.mjs", ".toml", ".yaml", ".yml"))
        or p.startswith("config/")
    ):
        return AppLayer.CONFIG.value

    if parts & {"shared", "common", "contracts", "types"}:
        return AppLayer.SHARED.value

    if parts & {"frontend", "client", "web", "components", "screens", "pages", "hooks", "stores", "store", "redux", "ui"}:
        return AppLayer.FRONTEND.value

    if parts & {"backend", "server", "api", "routes", "controllers", "handlers", "services", "repositories", "middleware", "middlewares"}:
        return AppLayer.BACKEND.value

    return AppLayer.UNKNOWN.value


def classify_file_target_type(path: str, layer: str, language: str | None = None) -> str:
    p = normalize_path(path).lower()
    parts = path_parts(p)
    name = Path(p).name

    if layer == AppLayer.DATABASE.value:
        if "migration" in parts or "migrations" in parts:
            return TargetType.MIGRATION.value
        if name.endswith(".sql"):
            return TargetType.TABLE.value

    if layer == AppLayer.TEST.value:
        return TargetType.TEST_CASE.value

    if layer in {AppLayer.CONFIG.value, AppLayer.INFRA.value}:
        if name == "package.json":
            return TargetType.PACKAGE.value
        return TargetType.CONFIG.value

    if "routes" in parts or "router" in name or "route" in name:
        return TargetType.ROUTE.value
    if "controllers" in parts or "controller" in name:
        return TargetType.CONTROLLER.value
    if "handlers" in parts or "handler" in name:
        return TargetType.HANDLER.value
    if "services" in parts or "service" in name:
        return TargetType.SERVICE.value
    if "repositories" in parts or "repository" in name or "repo" in name:
        return TargetType.REPOSITORY.value
    if "middleware" in parts or "middlewares" in parts:
        return TargetType.MIDDLEWARE.value
    if "schema" in parts or "schemas" in parts or "schema" in name:
        return TargetType.SCHEMA.value
    if "dto" in parts or "dto" in name:
        return TargetType.DTO.value
    if "model" in parts or "models" in parts or "entity" in name:
        return TargetType.MODEL.value

    if "components" in parts or name.endswith((".tsx", ".jsx")):
        return TargetType.COMPONENT.value
    if "screens" in parts:
        return TargetType.SCREEN.value
    if "pages" in parts or p.startswith("app/"):
        return TargetType.PAGE.value
    if "hooks" in parts or name.startswith("use"):
        return TargetType.HOOK.value
    if "stores" in parts or "store" in parts or "redux" in parts:
        return TargetType.STATE.value
    if "api" in parts and layer == AppLayer.FRONTEND.value:
        return TargetType.API_CLIENT.value

    return TargetType.FILE.value


def classify_symbol_target_type(kind: str, name: str, path: str, layer: str) -> str:
    low = name.lower()
    path_low = path.lower()
    file_type = classify_file_target_type(path, layer)

    if kind == "route":
        return TargetType.ROUTE.value
    if kind == "registration":
        return TargetType.REGISTRATION.value
    if kind == "table":
        return TargetType.TABLE.value
    if kind == "schema":
        return TargetType.SCHEMA.value
    if kind == "dto":
        return TargetType.DTO.value

    if low.endswith(("schema", "validator")) or "schema" in path_low:
        return TargetType.SCHEMA.value
    if low.endswith(("dto", "request", "response", "payload")):
        return TargetType.DTO.value
    if low.endswith(("service",)) or file_type == TargetType.SERVICE.value:
        return TargetType.SERVICE.value
    if low.endswith(("repository", "repo")) or file_type == TargetType.REPOSITORY.value:
        return TargetType.REPOSITORY.value
    if low.endswith(("controller",)) or file_type == TargetType.CONTROLLER.value:
        return TargetType.CONTROLLER.value
    if low.endswith(("handler",)) or file_type == TargetType.HANDLER.value:
        return TargetType.HANDLER.value
    if low.startswith("use") and layer == AppLayer.FRONTEND.value:
        return TargetType.HOOK.value
    if name[:1].isupper() and layer == AppLayer.FRONTEND.value:
        return TargetType.COMPONENT.value

    return TargetType.SYMBOL.value if kind in {"function", "method"} else file_type


class StructuralExtractor:
    def __init__(self, repo_path: Path) -> None:
        self.repo_path = repo_path

    def extract(
        self,
        files: list[ScannedFile],
    ) -> tuple[list[IndexNode], list[tuple[str, str]], list[DependencyEdge], list[dict[str, Any]], list[str]]:
        warnings: list[str] = []
        nodes: list[IndexNode] = []
        containment: list[tuple[str, str]] = []
        dependencies: list[DependencyEdge] = []
        file_rows: list[dict[str, Any]] = []

        project_node = IndexNode(
            id=None,
            stable_id=stable_id("project", self.repo_path.resolve().as_posix()),
            kind="project",
            name=self.repo_path.name,
            qualified_name=self.repo_path.name,
            path="",
            layer=AppLayer.UNKNOWN.value,
            target_type=TargetType.PROJECT.value,
            metadata={"repo_path": str(self.repo_path.resolve())},
        )
        nodes.append(project_node)

        directory_ids: dict[str, str] = {"": project_node.stable_id}
        file_node_ids: dict[str, str] = {}
        extracted_files: list[ExtractedFile] = []

        for scanned in files:
            layer = classify_layer(scanned.rel_path, scanned.language)
            file_target_type = classify_file_target_type(scanned.rel_path, layer, scanned.language)
            file_rows.append(
                {
                    "path": scanned.rel_path,
                    "language": scanned.language,
                    "source_hash": scanned.source_hash,
                    "size_bytes": scanned.size_bytes,
                    "mtime_ns": scanned.mtime_ns,
                    "layer": layer,
                    "target_type": file_target_type,
                }
            )

            parent_dir = ""
            parts = scanned.rel_path.split("/")[:-1]
            for idx, _part in enumerate(parts):
                dir_path = "/".join(parts[: idx + 1])
                if dir_path not in directory_ids:
                    dir_layer = classify_layer(dir_path)
                    sid = stable_id("directory", dir_path)
                    directory_ids[dir_path] = sid
                    parent = parent_dir
                    nodes.append(
                        IndexNode(
                            id=None,
                            stable_id=sid,
                            kind="directory",
                            name=Path(dir_path).name,
                            qualified_name=dir_path,
                            path=dir_path,
                            layer=dir_layer,
                            target_type=TargetType.DIRECTORY.value,
                            parent_stable_id=directory_ids[parent],
                            metadata={},
                        )
                    )
                    containment.append((directory_ids[parent], sid))
                parent_dir = dir_path

            file_sid = stable_id("file", scanned.rel_path)
            file_node_ids[scanned.rel_path] = file_sid

            try:
                text = scanned.abs_path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                warnings.append(f"Failed to read {scanned.rel_path}: {exc}")
                text = ""

            nodes.append(
                IndexNode(
                    id=None,
                    stable_id=file_sid,
                    kind="file",
                    name=Path(scanned.rel_path).name,
                    qualified_name=scanned.rel_path,
                    path=scanned.rel_path,
                    language=scanned.language,
                    layer=layer,
                    target_type=file_target_type,
                    parent_stable_id=directory_ids[parent_dir],
                    start_line=1,
                    end_line=text.count("\n") + 1 if text else 1,
                    source_hash=scanned.source_hash,
                    metadata={"size_bytes": scanned.size_bytes},
                    text=text,
                )
            )
            containment.append((directory_ids[parent_dir], file_sid))

            try:
                if scanned.language == "python":
                    extracted = self._extract_python(scanned, text, file_sid, layer)
                else:
                    extracted = self._extract_regex(scanned, text, file_sid, layer)
                extracted_files.append(extracted)
                nodes.extend(extracted.nodes)
                containment.extend(extracted.containment)
                dependencies.extend(extracted.dependency_edges)
            except Exception as exc:
                warnings.append(f"Extraction failed for {scanned.rel_path}: {exc}")

        existing_stable_ids = {n.stable_id for n in nodes}
        symbol_by_name: dict[str, list[IndexNode]] = {}
        for node in nodes:
            if node.kind in {"function", "method", "class", "schema", "dto", "type", "route", "table"}:
                symbol_by_name.setdefault(node.name, []).append(node)

        external_nodes: dict[str, IndexNode] = {}

        for extracted in extracted_files:
            source_file_sid = stable_id("file", extracted.file.rel_path)

            for import_name in extracted.imports:
                target_sid = self._resolve_import(import_name, extracted.file.rel_path, file_node_ids)
                if target_sid is None:
                    package = self._package_name(import_name)
                    target_sid = external_package_id(package)
                    if target_sid not in existing_stable_ids and target_sid not in external_nodes:
                        external_nodes[target_sid] = IndexNode(
                            id=None,
                            stable_id=target_sid,
                            kind="external_package",
                            name=package,
                            qualified_name=package,
                            layer=AppLayer.CONFIG.value,
                            target_type=TargetType.PACKAGE.value,
                            package_name=package,
                            metadata={"import": import_name},
                        )
                dependencies.append(
                    DependencyEdge(
                        source_stable_id=source_file_sid,
                        target_stable_id=target_sid,
                        edge_type=EdgeType.IMPORTS.value,
                        metadata={"import": import_name},
                    )
                )

            for source_sid, call_name, path in extracted.unresolved_calls:
                candidates = [n for n in symbol_by_name.get(call_name, []) if n.path == path] or symbol_by_name.get(call_name, [])
                for target in candidates[:1]:
                    dependencies.append(
                        DependencyEdge(
                            source_stable_id=source_sid,
                            target_stable_id=target.stable_id,
                            edge_type=EdgeType.CALLS.value,
                            confidence=0.8,
                            metadata={"call": call_name},
                        )
                    )

        nodes.extend(external_nodes.values())
        return nodes, containment, dependencies, file_rows, warnings

    def _extract_python(self, scanned: ScannedFile, text: str, file_sid: str, layer: str) -> ExtractedFile:
        lines = text.splitlines()
        nodes: list[IndexNode] = []
        containment: list[tuple[str, str]] = []
        dependencies: list[DependencyEdge] = []
        imports: list[str] = []
        unresolved_calls: list[tuple[str, str, str]] = []

        tree = ast.parse(text or "\n")
        class_stack: list[tuple[str, str]] = []

        def qname(name: str) -> str:
            return ".".join([item[0] for item in class_stack] + [name])

        def visit_body(body: list[ast.stmt], parent_sid: str) -> None:
            for stmt in body:
                if isinstance(stmt, ast.Import):
                    for alias in stmt.names:
                        imports.append(alias.name)
                    continue

                if isinstance(stmt, ast.ImportFrom):
                    module = "." * stmt.level + (stmt.module or "")
                    imports.append(module.strip(".") or stmt.module or "relative")
                    continue

                if isinstance(stmt, ast.ClassDef):
                    bases = [self._ast_name(base) for base in stmt.bases if self._ast_name(base)]
                    kind = "schema" if any(base.endswith(("BaseModel", "TypedDict")) or base in {"Schema"} for base in bases) else "class"
                    target_type = classify_symbol_target_type(kind, stmt.name, scanned.rel_path, layer)
                    sid = symbol_stable_id(kind, scanned.rel_path, qname(stmt.name))
                    node = IndexNode(
                        id=None,
                        stable_id=sid,
                        kind=kind,
                        name=stmt.name,
                        qualified_name=qname(stmt.name),
                        path=scanned.rel_path,
                        language=scanned.language,
                        layer=layer,
                        target_type=target_type,
                        parent_stable_id=parent_sid,
                        start_line=stmt.lineno,
                        end_line=getattr(stmt, "end_lineno", None),
                        source_hash=scanned.source_hash,
                        schema_name=stmt.name if target_type == TargetType.SCHEMA.value else None,
                        metadata={"bases": bases},
                        text=snippet(lines, stmt.lineno, getattr(stmt, "end_lineno", None)),
                    )
                    nodes.append(node)
                    containment.append((parent_sid, sid))
                    for base in bases:
                        unresolved_calls.append((sid, base.split(".")[-1], scanned.rel_path))
                    class_stack.append((stmt.name, sid))
                    visit_body(stmt.body, sid)
                    class_stack.pop()
                    continue

                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    kind = "method" if class_stack else "function"
                    decorators = [self._ast_name(d) for d in stmt.decorator_list if self._ast_name(d)]
                    args = [a.arg for a in stmt.args.args]
                    returns = self._ast_name(stmt.returns) if stmt.returns else None
                    target_type = classify_symbol_target_type(kind, stmt.name, scanned.rel_path, layer)
                    sid = symbol_stable_id(kind, scanned.rel_path, qname(stmt.name))
                    node = IndexNode(
                        id=None,
                        stable_id=sid,
                        kind=kind,
                        name=stmt.name,
                        qualified_name=qname(stmt.name),
                        path=scanned.rel_path,
                        language=scanned.language,
                        layer=layer,
                        target_type=target_type,
                        parent_stable_id=parent_sid,
                        start_line=stmt.lineno,
                        end_line=getattr(stmt, "end_lineno", None),
                        source_hash=scanned.source_hash,
                        metadata={
                            "args": args,
                            "returns": returns,
                            "decorators": decorators,
                            "async": isinstance(stmt, ast.AsyncFunctionDef),
                        },
                        text=snippet(lines, stmt.lineno, getattr(stmt, "end_lineno", None)),
                    )
                    nodes.append(node)
                    containment.append((parent_sid, sid))

                    route_info = self._python_route_from_decorator_nodes(stmt.decorator_list)
                    if route_info:
                        route_sid = symbol_stable_id("route", scanned.rel_path, f"{route_info['method']} {route_info['path']}")
                        route_node = IndexNode(
                            id=None,
                            stable_id=route_sid,
                            kind="route",
                            name=f"{route_info['method']} {route_info['path']}",
                            qualified_name=f"{route_info['method']} {route_info['path']}",
                            path=scanned.rel_path,
                            language=scanned.language,
                            layer=AppLayer.BACKEND.value,
                            target_type=TargetType.ROUTE.value,
                            parent_stable_id=file_sid,
                            start_line=stmt.lineno,
                            end_line=getattr(stmt, "end_lineno", None),
                            source_hash=scanned.source_hash,
                            route_method=route_info["method"],
                            route_path=route_info["path"],
                            metadata=route_info,
                            text=snippet(lines, stmt.lineno, getattr(stmt, "end_lineno", None)),
                        )
                        nodes.append(route_node)
                        containment.append((file_sid, route_sid))
                        dependencies.append(DependencyEdge(route_sid, sid, EdgeType.HANDLES.value, metadata=route_info))

                    for sub in ast.walk(stmt):
                        if isinstance(sub, ast.Call):
                            name = self._ast_name(sub.func)
                            if name:
                                unresolved_calls.append((sid, name.split(".")[-1], scanned.rel_path))
                        elif isinstance(sub, ast.AnnAssign):
                            ann = self._ast_name(sub.annotation)
                            if ann:
                                unresolved_calls.append((sid, ann.split(".")[-1], scanned.rel_path))

        visit_body(tree.body, file_sid)
        return ExtractedFile(scanned, nodes, containment, dependencies, imports, unresolved_calls)

    def _extract_regex(self, scanned: ScannedFile, text: str, file_sid: str, layer: str) -> ExtractedFile:
        lines = text.splitlines()
        nodes: list[IndexNode] = []
        containment: list[tuple[str, str]] = []
        dependencies: list[DependencyEdge] = []
        imports: list[str] = []
        unresolved_calls: list[tuple[str, str, str]] = []

        for match in re.finditer(r"import\s+(?:[^'\"]+\s+from\s+)?['\"]([^'\"]+)['\"]", text):
            imports.append(match.group(1))
        for match in re.finditer(r"require\(['\"]([^'\"]+)['\"]\)", text):
            imports.append(match.group(1))

        if scanned.language == "json" and Path(scanned.rel_path).name == "package.json":
            self._extract_package_json(scanned, text, file_sid, nodes, containment, dependencies)

        if scanned.language in {"sql", "prisma"} or classify_file_target_type(scanned.rel_path, layer) == TargetType.MIGRATION.value:
            self._extract_tables(scanned, text, file_sid, nodes, containment, dependencies, layer)

        symbol_patterns = [
            ("class", rf"\bclass\s+({_IDENTIFIER})(?:\s+extends\s+({_IDENTIFIER}))?"),
            ("schema", rf"\b(?:interface|type)\s+({_IDENTIFIER})\b"),
            ("function", rf"\b(?:export\s+)?(?:async\s+)?function\s+({_IDENTIFIER})\s*\("),
            ("function", rf"\b(?:export\s+)?(?:const|let|var)\s+({_IDENTIFIER})\s*=\s*(?:async\s*)?(?:\([^)]*\)|{_IDENTIFIER})\s*=>"),
        ]

        occupied: set[tuple[int, str]] = set()
        for kind, pattern in symbol_patterns:
            for match in re.finditer(pattern, text):
                name = match.group(1)
                start_line = text[: match.start()].count("\n") + 1
                if (start_line, name) in occupied:
                    continue
                occupied.add((start_line, name))
                indent = len(lines[start_line - 1]) - len(lines[start_line - 1].lstrip()) if start_line - 1 < len(lines) else 0
                end_line = estimate_end_line(lines, start_line, indent)

                real_kind = self._kind_from_symbol(kind, name)
                target_type = classify_symbol_target_type(real_kind, name, scanned.rel_path, layer)
                sid = symbol_stable_id(real_kind, scanned.rel_path, name)
                meta: dict[str, Any] = {}

                if kind == "class" and match.lastindex and match.group(2):
                    meta["extends"] = match.group(2)
                    unresolved_calls.append((sid, match.group(2), scanned.rel_path))

                node = IndexNode(
                    id=None,
                    stable_id=sid,
                    kind=real_kind,
                    name=name,
                    qualified_name=name,
                    path=scanned.rel_path,
                    language=scanned.language,
                    layer=layer,
                    target_type=target_type,
                    parent_stable_id=file_sid,
                    start_line=start_line,
                    end_line=end_line,
                    source_hash=scanned.source_hash,
                    schema_name=name if target_type == TargetType.SCHEMA.value else None,
                    metadata=meta,
                    text=snippet(lines, start_line, end_line),
                )
                nodes.append(node)
                containment.append((file_sid, sid))

        self._extract_routes(scanned, text, file_sid, nodes, containment, dependencies)
        self._extract_registrations(scanned, text, file_sid, nodes, containment, dependencies)

        for match in re.finditer(r"\b([A-Za-z_$][\w$]*)\s*\(([^)]*)\)", text):
            call_name = match.group(1)
            if call_name in {"if", "for", "while", "switch", "catch", "function", "return"}:
                continue
            line_no = text[: match.start()].count("\n") + 1
            owner = self._nearest_symbol(nodes, scanned.rel_path, line_no)
            if owner:
                unresolved_calls.append((owner.stable_id, call_name, scanned.rel_path))

        return ExtractedFile(scanned, nodes, containment, dependencies, imports, unresolved_calls)

    def _extract_routes(
        self,
        scanned: ScannedFile,
        text: str,
        file_sid: str,
        nodes: list[IndexNode],
        containment: list[tuple[str, str]],
        dependencies: list[DependencyEdge],
    ) -> None:
        lines = text.splitlines()
        route_patterns = [
            r"\b(?:app|server|fastify|router)\.(get|post|put|patch|delete|options|head)\s*\(\s*['\"]([^'\"]+)['\"]",
            r"\b(?:app|server|fastify|router)\.route\s*\(\s*\{[^}]*method\s*:\s*['\"]([^'\"]+)['\"][^}]*url\s*:\s*['\"]([^'\"]+)['\"]",
            r"\b(?:GET|POST|PUT|PATCH|DELETE|OPTIONS|HEAD)\s+([/\w:.-]+)",
        ]
        for pattern in route_patterns:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE | re.DOTALL):
                if len(match.groups()) == 1:
                    method = "UNKNOWN"
                    route_path = match.group(1)
                else:
                    method = match.group(1).upper()
                    route_path = match.group(2)

                start_line = text[: match.start()].count("\n") + 1
                end_line = min(len(lines), start_line + 30)
                name = f"{method} {route_path}"
                route_sid = symbol_stable_id("route", scanned.rel_path, name)
                if any(n.stable_id == route_sid for n in nodes):
                    continue

                route_node = IndexNode(
                    id=None,
                    stable_id=route_sid,
                    kind="route",
                    name=name,
                    qualified_name=name,
                    path=scanned.rel_path,
                    language=scanned.language,
                    layer=AppLayer.BACKEND.value,
                    target_type=TargetType.ROUTE.value,
                    parent_stable_id=file_sid,
                    start_line=start_line,
                    end_line=end_line,
                    source_hash=scanned.source_hash,
                    route_method=method,
                    route_path=route_path,
                    metadata={"method": method, "path": route_path},
                    text=snippet(lines, start_line, end_line),
                )
                nodes.append(route_node)
                containment.append((file_sid, route_sid))

                owner = self._nearest_symbol(nodes, scanned.rel_path, start_line)
                if owner:
                    dependencies.append(
                        DependencyEdge(
                            route_sid,
                            owner.stable_id,
                            EdgeType.HANDLES.value,
                            metadata={"method": method, "path": route_path},
                        )
                    )

    def _extract_registrations(
        self,
        scanned: ScannedFile,
        text: str,
        file_sid: str,
        nodes: list[IndexNode],
        containment: list[tuple[str, str]],
        dependencies: list[DependencyEdge],
    ) -> None:
        lines = text.splitlines()
        patterns = [
            r"\b(?:app|server|fastify)\.register\s*\(\s*([A-Za-z_$][\w$]*)\s*(?:,\s*\{[^}]*prefix\s*:\s*['\"]([^'\"]+)['\"])?",
            r"\b(?:app|server|router)\.use\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*([A-Za-z_$][\w$]*)",
        ]
        for pattern in patterns:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE | re.DOTALL):
                start_line = text[: match.start()].count("\n") + 1
                if "register" in match.group(0):
                    registered_symbol = match.group(1)
                    mount_path = match.group(2) or ""
                else:
                    mount_path = match.group(1)
                    registered_symbol = match.group(2)

                name = f"register {registered_symbol} {mount_path}".strip()
                sid = symbol_stable_id("registration", scanned.rel_path, f"{name}:{start_line}")
                node = IndexNode(
                    id=None,
                    stable_id=sid,
                    kind="registration",
                    name=name,
                    qualified_name=name,
                    path=scanned.rel_path,
                    language=scanned.language,
                    layer=AppLayer.BACKEND.value,
                    target_type=TargetType.REGISTRATION.value,
                    operation=Operation.REGISTER.value,
                    parent_stable_id=file_sid,
                    start_line=start_line,
                    end_line=min(len(lines), start_line + 8),
                    source_hash=scanned.source_hash,
                    route_path=mount_path or None,
                    metadata={"registered_symbol": registered_symbol, "mount_path": mount_path},
                    text=snippet(lines, start_line, min(len(lines), start_line + 8)),
                )
                nodes.append(node)
                containment.append((file_sid, sid))

    def _extract_tables(
        self,
        scanned: ScannedFile,
        text: str,
        file_sid: str,
        nodes: list[IndexNode],
        containment: list[tuple[str, str]],
        dependencies: list[DependencyEdge],
        layer: str,
    ) -> None:
        lines = text.splitlines()
        patterns = [
            r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"`]?([A-Za-z_][\w.]*)[\"`]?",
            r"\bALTER\s+TABLE\s+[\"`]?([A-Za-z_][\w.]*)[\"`]?",
            r"\bmodel\s+([A-Za-z_][\w]*)\s*\{",
        ]
        for pattern in patterns:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                table_name = match.group(1)
                start_line = text[: match.start()].count("\n") + 1
                sid = symbol_stable_id("table", scanned.rel_path, table_name)
                if any(n.stable_id == sid for n in nodes):
                    continue
                node = IndexNode(
                    id=None,
                    stable_id=sid,
                    kind="table",
                    name=table_name,
                    qualified_name=table_name,
                    path=scanned.rel_path,
                    language=scanned.language,
                    layer=AppLayer.DATABASE.value,
                    target_type=TargetType.TABLE.value,
                    parent_stable_id=file_sid,
                    start_line=start_line,
                    end_line=estimate_end_line(lines, start_line, 0),
                    source_hash=scanned.source_hash,
                    table_name=table_name,
                    metadata={"table_name": table_name},
                    text=snippet(lines, start_line, estimate_end_line(lines, start_line, 0)),
                )
                nodes.append(node)
                containment.append((file_sid, sid))
                dependencies.append(DependencyEdge(file_sid, sid, EdgeType.DEFINES_TABLE.value, metadata={"table": table_name}))

    def _extract_package_json(
        self,
        scanned: ScannedFile,
        text: str,
        file_sid: str,
        nodes: list[IndexNode],
        containment: list[tuple[str, str]],
        dependencies: list[DependencyEdge],
    ) -> None:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return

        for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
            deps = data.get(section)
            if not isinstance(deps, dict):
                continue
            for package, version in deps.items():
                package_sid = external_package_id(package)
                if not any(n.stable_id == package_sid for n in nodes):
                    nodes.append(
                        IndexNode(
                            id=None,
                            stable_id=package_sid,
                            kind="external_package",
                            name=package,
                            qualified_name=package,
                            layer=AppLayer.CONFIG.value,
                            target_type=TargetType.PACKAGE.value,
                            package_name=package,
                            metadata={"version": str(version), "section": section},
                        )
                    )
                dependencies.append(
                    DependencyEdge(
                        file_sid,
                        package_sid,
                        EdgeType.PACKAGE_DEP.value,
                        metadata={"package": package, "version": str(version), "section": section},
                    )
                )

    def _resolve_import(self, import_name: str, source_path: str, file_node_ids: dict[str, str]) -> str | None:
        if import_name.startswith("."):
            base = Path(source_path).parent.as_posix()
            raw = posixpath.normpath(posixpath.join(base, import_name))
        else:
            raw = import_name

        candidates = [raw]
        for ext in [".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json"]:
            candidates.append(raw + ext)
            candidates.append(f"{raw}/index{ext}")
            candidates.append(f"{raw}/__init__{ext}")
        candidates.extend([raw.replace(".", "/") + ".py", raw.replace(".", "/") + "/__init__.py"])

        for candidate in candidates:
            clean = normalize_path(candidate)
            if clean in file_node_ids:
                return file_node_ids[clean]
        return None

    def _package_name(self, import_name: str) -> str:
        if import_name.startswith("@"):
            parts = import_name.split("/")
            return "/".join(parts[:2]) if len(parts) >= 2 else import_name
        return import_name.split(".")[0].split("/")[0].strip("@") or import_name

    def _kind_from_symbol(self, kind: str, name: str) -> str:
        low = name.lower()
        if kind == "schema":
            if low.endswith(("dto", "request", "response", "payload")):
                return "dto"
            if low.endswith(("schema", "validator")):
                return "schema"
            return "type"
        return kind

    def _ast_name(self, node: ast.AST | None) -> str | None:
        if node is None:
            return None
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            base = self._ast_name(node.value)
            return f"{base}.{node.attr}" if base else node.attr
        if isinstance(node, ast.Subscript):
            return self._ast_name(node.value)
        if isinstance(node, ast.Constant):
            return str(node.value)
        if isinstance(node, ast.Call):
            return self._ast_name(node.func)
        return None

    def _python_route_from_decorator_nodes(self, decorators: list[ast.expr]) -> dict[str, str] | None:
        for decorator in decorators:
            call = decorator if isinstance(decorator, ast.Call) else None
            target = call.func if call else decorator
            name = self._ast_name(target)
            if not name:
                continue
            low = name.lower()
            for method in ["get", "post", "put", "patch", "delete", "options", "head"]:
                if low.endswith(f".{method}") or low == method:
                    route_path = "<unknown-path>"
                    if call and call.args and isinstance(call.args[0], ast.Constant):
                        route_path = str(call.args[0].value)
                    return {"method": method.upper(), "path": route_path}
        return None

    def _nearest_symbol(self, nodes: list[IndexNode], path: str, line_no: int) -> IndexNode | None:
        candidates = [
            n
            for n in nodes
            if n.path == path
            and n.kind in {"function", "method", "class", "schema", "dto", "type"}
            and n.start_line
            and n.end_line
            and n.start_line <= line_no <= n.end_line
        ]
        if not candidates:
            return None
        return sorted(candidates, key=lambda n: (n.start_line or 0), reverse=True)[0]
