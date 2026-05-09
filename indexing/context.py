from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from typing import Iterable

from .models import (
    AppLayer,
    ContextRetrievalRequest,
    ContextRetrievalResult,
    ContextUnit,
    DependencyEdge,
    IndexNode,
    NodeRef,
    SearchResult,
    TargetType,
)
from .storage import SQLiteIndexStore


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def parse_route_query(route: str) -> tuple[str | None, str]:
    parts = route.strip().split(maxsplit=1)
    if len(parts) == 2 and parts[0].upper() in {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}:
        return parts[0].upper(), parts[1]
    return None, route.strip()


class ContextRetrievalService:
    def __init__(self, store: SQLiteIndexStore, repo_path: Path) -> None:
        self.store = store
        self.repo_path = repo_path

    def resolve_node(self, ref: NodeRef | str, *, default_kind: str | None = None) -> IndexNode | None:
        if isinstance(ref, str):
            node = self.store.get_node_by_stable_id(ref)
            if node:
                return node
            node = self.store.get_node_by_path(ref, default_kind)
            if node:
                return node
            matches = self.store.find_nodes_by_name(ref, default_kind, limit=1)
            return matches[0] if matches else None

        if ref.stable_id:
            node = self.store.get_node_by_stable_id(ref.stable_id)
            if node:
                return node
        if ref.path:
            node = self.store.get_node_by_path(ref.path, ref.kind or default_kind)
            if node:
                return node
        if ref.route_path:
            matches = self.store.find_nodes(
                target_type=TargetType.ROUTE.value,
                route_method=ref.route_method,
                route_path=ref.route_path,
                limit=1,
            )
            if matches:
                return matches[0]
        if ref.schema_name:
            matches = self.store.find_nodes(schema_name=ref.schema_name, limit=1)
            if matches:
                return matches[0]
        if ref.table_name:
            matches = self.store.find_nodes(table_name=ref.table_name, limit=1)
            if matches:
                return matches[0]
        if ref.name:
            matches = self.store.find_nodes_by_name(ref.name, ref.kind or default_kind, limit=1)
            return matches[0] if matches else None
        return None

    def get_project_structure(self, max_depth: int = 12) -> dict:
        project = next((node for node in self.store.all_nodes() if node.kind == "project"), None)
        if not project:
            return {}

        def build(node: IndexNode, depth: int) -> dict:
            item = {
                "kind": node.kind,
                "name": node.name,
                "stable_id": node.stable_id,
                "path": node.path,
                "layer": node.layer,
                "target_type": node.target_type,
            }
            if node.route_path:
                item["route"] = {
                    "method": node.route_method,
                    "path": node.route_path,
                }
            if node.schema_name:
                item["schema_name"] = node.schema_name
            if node.table_name:
                item["table_name"] = node.table_name
            if depth < max_depth:
                children = self.store.children(node.stable_id)
                item["children"] = [
                    build(child, depth + 1)
                    for child in children
                    if child.kind in {"directory", "file", "module", "route", "registration", "table"}
                ]
            return item

        return build(project, 0)

    def search_symbols(self, query: str, kinds: list[str] | None = None, limit: int = 20) -> list[SearchResult]:
        return [SearchResult(node=node, score=1.0, match_reason="symbol") for node in self.store.search_symbols(query, kinds, limit)]

    def search_metadata(self, key: str | None = None, value: str | None = None, limit: int = 50) -> list[SearchResult]:
        return [SearchResult(node=node, score=1.0, match_reason="metadata") for node in self.store.search_metadata(key, value, limit)]

    def search_full_text(self, query: str, limit: int = 20) -> list[SearchResult]:
        return [SearchResult(node=node, score=1.0, match_reason="full_text") for node in self.store.search_full_text(query, limit)]

    def search_by_target(
        self,
        *,
        layer: str | None = None,
        target_type: str | None = None,
        path: str | None = None,
        symbol: str | None = None,
        route_method: str | None = None,
        route_path: str | None = None,
        schema_name: str | None = None,
        table_name: str | None = None,
        package_name: str | None = None,
        limit: int = 50,
    ) -> list[SearchResult]:
        matches: list[IndexNode] = []

        if symbol:
            matches.extend(self.store.search_symbols(symbol, limit=limit))

        matches.extend(
            self.store.find_nodes(
                layer=layer,
                target_type=target_type,
                path=path,
                route_method=route_method,
                route_path=route_path,
                schema_name=schema_name,
                table_name=table_name,
                package_name=package_name,
                limit=limit,
            )
        )

        seen: set[str] = set()
        out: list[SearchResult] = []
        for node in matches:
            if node.stable_id in seen:
                continue
            seen.add(node.stable_id)
            out.append(SearchResult(node=node, score=1.0, match_reason="target"))
        return out[:limit]

    def get_dependencies(self, target: NodeRef | str, depth: int = 1, edge_types: list[str] | None = None) -> list[DependencyEdge]:
        node = self.resolve_node(target)
        if not node:
            return []
        return self.store.dependency_edges(node.stable_id, direction="out", depth=depth, edge_types=edge_types)

    def get_usages(self, target: NodeRef | str, depth: int = 1, edge_types: list[str] | None = None) -> list[DependencyEdge]:
        node = self.resolve_node(target)
        if not node:
            return []
        return self.store.dependency_edges(node.stable_id, direction="in", depth=depth, edge_types=edge_types)

    def context_for_node(
        self,
        node: IndexNode,
        *,
        reason: str,
        include_children: bool = True,
        max_tokens: int = 4000,
    ) -> list[ContextUnit]:
        nodes = [node]
        if include_children and node.kind in {"project", "directory", "file", "class", "schema", "route", "registration", "table"}:
            nodes.extend(self.store.descendants(node.stable_id, max_depth=3))
        return self._units_from_nodes(nodes, reason=reason, max_tokens=max_tokens)

    def context_for_layer(self, layer: str, max_tokens: int = 8000) -> list[ContextUnit]:
        nodes = self.store.find_nodes(layer=layer, limit=200)
        return self._units_from_nodes(nodes, reason=f"{layer} layer context", max_tokens=max_tokens)

    def context_for_target_type(self, target_type: str, max_tokens: int = 8000) -> list[ContextUnit]:
        nodes = self.store.find_nodes(target_type=target_type, limit=200)
        return self._units_from_nodes(nodes, reason=f"{target_type} target context", max_tokens=max_tokens)

    def retrieve(self, request: ContextRetrievalRequest) -> ContextRetrievalResult:
        selected: OrderedDict[str, IndexNode] = OrderedDict()
        missing: list[str] = []
        warnings: list[str] = []

        def add(node: IndexNode | None, missing_label: str | None = None) -> None:
            if node:
                selected[node.stable_id] = node
            elif missing_label:
                missing.append(missing_label)

        for path in request.target_paths:
            add(self.resolve_node(NodeRef(path=path)), f"path:{path}")

        for symbol in request.target_symbols:
            matches = self.store.search_symbols(symbol, limit=10)
            if matches:
                for node in matches:
                    add(node)
            else:
                missing.append(f"symbol:{symbol}")

        if request.route_path:
            matches = self.store.find_nodes(
                target_type=TargetType.ROUTE.value,
                route_method=request.route_method,
                route_path=request.route_path,
                limit=10,
            )
            if matches:
                for node in matches:
                    add(node)
            else:
                missing.append(f"route:{request.route_method or ''} {request.route_path}".strip())

        for route in request.target_routes:
            method, path = parse_route_query(route)
            matches = self.store.find_nodes(
                target_type=TargetType.ROUTE.value,
                route_method=method,
                route_path=path,
                limit=10,
            )
            if not matches:
                matches = self.store.search_symbols(route, kinds=["route"], limit=10)
            if matches:
                for node in matches:
                    add(node)
            else:
                missing.append(f"route:{route}")

        for schema in request.target_schemas:
            matches = self.store.find_nodes(schema_name=schema, limit=10)
            if not matches:
                matches = self.store.search_symbols(schema, kinds=["schema", "dto", "type"], limit=10)
            if matches:
                for node in matches:
                    add(node)
            else:
                missing.append(f"schema:{schema}")

        for table in request.target_tables:
            matches = self.store.find_nodes(table_name=table, limit=10)
            if not matches:
                matches = self.store.search_symbols(table, kinds=["table"], limit=10)
            if matches:
                for node in matches:
                    add(node)
            else:
                missing.append(f"table:{table}")

        for package in request.target_packages:
            matches = self.store.find_nodes(package_name=package, limit=10)
            if not matches:
                matches = self.store.search_symbols(package, kinds=["external_package"], limit=10)
            if matches:
                for node in matches:
                    add(node)
            else:
                missing.append(f"package:{package}")

        # Deterministic dimension retrieval.
        for layer in request.layers:
            for target_type in request.target_types or [None]:
                matches = self.store.find_nodes(layer=layer, target_type=target_type, limit=50)
                for node in matches:
                    add(node)

        if request.target_types and not request.layers:
            for target_type in request.target_types:
                matches = self.store.find_nodes(target_type=target_type, limit=50)
                for node in matches:
                    add(node)

        # Sparse plan fallback: symbol/text search from task description.
        if not selected:
            for result in self.search_symbols(request.task_description, limit=10):
                add(result.node)
            for result in self.search_full_text(request.task_description, limit=10):
                add(result.node)

        edges: list[DependencyEdge] = []
        if request.include_dependencies or request.include_usages:
            seed_ids = list(selected.keys())
            for stable_id in seed_ids:
                if request.include_dependencies:
                    deps = self.store.dependency_edges(stable_id, direction="out", depth=request.dependency_depth)
                    edges.extend(deps)
                    for node in self.store.nodes_by_stable_ids(edge.target_stable_id for edge in deps):
                        add(node)
                if request.include_usages:
                    uses = self.store.dependency_edges(stable_id, direction="in", depth=request.dependency_depth)
                    edges.extend(uses)
                    for node in self.store.nodes_by_stable_ids(edge.source_stable_id for edge in uses):
                        add(node)

        units = self._units_from_nodes(selected.values(), reason="retrieval request", max_tokens=request.max_tokens)
        node_ids = {unit.node.stable_id for unit in units}

        filtered_edges: list[DependencyEdge] = []
        seen_edges: set[tuple[str, str, str, str]] = set()
        for edge in edges:
            key = (edge.source_stable_id, edge.target_stable_id, edge.edge_type, str(edge.metadata))
            if key in seen_edges:
                continue
            if edge.source_stable_id in node_ids or edge.target_stable_id in node_ids:
                filtered_edges.append(edge)
                seen_edges.add(key)

        return ContextRetrievalResult(
            request=request,
            units=units,
            nodes=[unit.node for unit in units],
            dependency_edges=filtered_edges,
            total_tokens=sum(unit.token_count for unit in units),
            missing=missing,
            warnings=warnings,
        )

    def _units_from_nodes(self, nodes: Iterable[IndexNode], *, reason: str, max_tokens: int) -> list[ContextUnit]:
        units: list[ContextUnit] = []
        used_tokens = 0
        seen: set[str] = set()

        for node in nodes:
            if node.stable_id in seen:
                continue
            seen.add(node.stable_id)

            text = self._snippet_for_node(node)
            token_count = estimate_tokens(text)
            if used_tokens + token_count > max_tokens and units:
                break

            units.append(
                ContextUnit(
                    node=node,
                    file_path=node.path,
                    source_snippet=text,
                    metadata={
                        **node.metadata,
                        "layer": node.layer,
                        "target_type": node.target_type,
                        "operation": node.operation,
                        "route_method": node.route_method,
                        "route_path": node.route_path,
                        "schema_name": node.schema_name,
                        "table_name": node.table_name,
                        "package_name": node.package_name,
                    },
                    token_count=token_count,
                    included_reason=reason,
                )
            )
            used_tokens += token_count

        return units

    def _snippet_for_node(self, node: IndexNode) -> str:
        if node.text:
            return node.text

        if not node.path:
            return f"{node.kind}: {node.qualified_name}"

        file_node = self.store.get_node_by_path(node.path, "file")
        if file_node and file_node.text:
            lines = file_node.text.splitlines()
            if node.start_line:
                start = max(0, node.start_line - 1)
                end = node.end_line or node.start_line
                return "\n".join(lines[start:end])
            return file_node.text

        return f"{node.kind}: {node.qualified_name}"
