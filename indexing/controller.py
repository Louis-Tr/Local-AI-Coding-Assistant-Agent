from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .context import ContextRetrievalService
from .indexer import IndexingEngine
from .models import (
    AppLayer,
    BuildReport,
    ContextRetrievalRequest,
    ContextRetrievalResult,
    ContextUnit,
    DependencyEdge,
    IndexNode,
    IndexStatus,
    IndexingConfig,
    NodeRef,
    SearchResult,
    TargetType,
)
from .storage import SQLiteIndexStore


class IndexSystemController:
    """
    Agent-facing API for deterministic web/app indexing and context retrieval.

    Main retrieval dimensions:
    - task_level
    - layer
    - target_type
    - path/symbol
    - route_method + route_path
    - schema/table/package
    """

    def __init__(self, config: IndexingConfig) -> None:
        self.config = config
        self.config.storage_path.mkdir(parents=True, exist_ok=True)
        self.store = SQLiteIndexStore(self.config.db_path)
        self.engine = IndexingEngine(config, self.store)
        self.context = ContextRetrievalService(self.store, config.repo_path)

    # ------------------------------------------------------------------
    # Build/index lifecycle
    # ------------------------------------------------------------------
    def run_indexing(self) -> BuildReport:
        return self.engine.run_indexing()

    def rebuild_index(self) -> BuildReport:
        return self.engine.rebuild_index()

    def get_index_status(self) -> IndexStatus:
        row = self.store.latest_run()
        warnings = json.loads(row["warnings_json"]) if row and row["warnings_json"] else []
        return IndexStatus(
            has_index=self.store.has_successful_run(),
            repo_path=str(self.config.repo_path),
            db_path=str(self.config.db_path),
            last_run_id=int(row["id"]) if row else None,
            last_run_type=str(row["run_type"]) if row else None,
            last_status=str(row["status"]) if row else None,
            last_completed_at=str(row["completed_at"]) if row and row["completed_at"] else None,
            scanned_files=int(row["scanned_files"]) if row else 0,
            indexed_files=int(row["indexed_files"]) if row else 0,
            changed_files=int(row["changed_files"]) if row else 0,
            deleted_files=int(row["deleted_files"]) if row else 0,
            node_counts={
                "by_kind": self.store.counts_by_kind(),
                "by_layer": self.store.counts_by_layer(),
                "by_target_type": self.store.counts_by_target_type(),
            },
            edge_counts=self.store.counts_by_edge_type(),
            warnings=warnings,
        )

    # ------------------------------------------------------------------
    # ContextAgent methods
    # ------------------------------------------------------------------
    def retrieve_context(self, request: ContextRetrievalRequest) -> ContextRetrievalResult:
        return self.context.retrieve(request)

    def get_agent_context(
        self,
        *,
        task_description: str,
        task_level: str = "request",
        layers: list[str] | None = None,
        target_types: list[str] | None = None,
        target_paths: list[str] | None = None,
        target_symbols: list[str] | None = None,
        route_method: str | None = None,
        route_path: str | None = None,
        target_routes: list[str] | None = None,
        target_schemas: list[str] | None = None,
        target_tables: list[str] | None = None,
        target_packages: list[str] | None = None,
        max_tokens: int = 8000,
    ) -> ContextRetrievalResult:
        return self.retrieve_context(
            ContextRetrievalRequest(
                task_description=task_description,
                task_level=task_level,
                layers=layers or [],
                target_types=target_types or [],
                target_paths=target_paths or [],
                target_symbols=target_symbols or [],
                route_method=route_method,
                route_path=route_path,
                target_routes=target_routes or [],
                target_schemas=target_schemas or [],
                target_tables=target_tables or [],
                target_packages=target_packages or [],
                max_tokens=max_tokens,
            )
        )

    def get_project_structure(self, max_depth: int = 12) -> dict[str, Any]:
        return self.context.get_project_structure(max_depth=max_depth)

    def get_project_context(self, max_tokens: int = 8000) -> list[ContextUnit]:
        project = next((node for node in self.store.all_nodes() if node.kind == "project"), None)
        return self.context.context_for_node(project, reason="project context", max_tokens=max_tokens) if project else []

    def get_layer_context(self, layer: str, max_tokens: int = 8000) -> list[ContextUnit]:
        return self.context.context_for_layer(layer, max_tokens=max_tokens)

    def get_target_type_context(self, target_type: str, max_tokens: int = 8000) -> list[ContextUnit]:
        return self.context.context_for_target_type(target_type, max_tokens=max_tokens)

    def get_file_context(self, file_path: str, max_tokens: int = 8000) -> list[ContextUnit]:
        node = self.context.resolve_node(NodeRef(path=file_path), default_kind="file")
        return self.context.context_for_node(node, reason="file context", max_tokens=max_tokens) if node else []

    def get_symbol_context(self, symbol_name: str, max_tokens: int = 8000) -> list[ContextUnit]:
        node = self.context.resolve_node(NodeRef(name=symbol_name))
        return self.context.context_for_node(node, reason="symbol context", max_tokens=max_tokens) if node else []

    def get_route_context(
        self,
        route_path: str,
        route_method: str | None = None,
        max_tokens: int = 8000,
    ) -> list[ContextUnit]:
        node = self.context.resolve_node(
            NodeRef(
                target_type=TargetType.ROUTE.value,
                route_method=route_method,
                route_path=route_path,
            )
        )
        return self.context.context_for_node(node, reason="route context", max_tokens=max_tokens) if node else []

    def get_schema_context(self, schema_name: str, max_tokens: int = 8000) -> list[ContextUnit]:
        node = self.context.resolve_node(NodeRef(schema_name=schema_name))
        return self.context.context_for_node(node, reason="schema context", max_tokens=max_tokens) if node else []

    def get_table_context(self, table_name: str, max_tokens: int = 8000) -> list[ContextUnit]:
        node = self.context.resolve_node(NodeRef(table_name=table_name))
        return self.context.context_for_node(node, reason="table context", max_tokens=max_tokens) if node else []

    # ------------------------------------------------------------------
    # Deterministic lookup/search methods
    # ------------------------------------------------------------------
    def resolve_node(self, ref: NodeRef | str, default_kind: str | None = None) -> IndexNode | None:
        return self.context.resolve_node(ref, default_kind=default_kind)

    def search_symbols(self, query: str, kinds: list[str] | None = None, limit: int = 20) -> list[SearchResult]:
        return self.context.search_symbols(query, kinds=kinds, limit=limit)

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
        return self.context.search_by_target(
            layer=layer,
            target_type=target_type,
            path=path,
            symbol=symbol,
            route_method=route_method,
            route_path=route_path,
            schema_name=schema_name,
            table_name=table_name,
            package_name=package_name,
            limit=limit,
        )

    def search_metadata(self, key: str | None = None, value: str | None = None, limit: int = 50) -> list[SearchResult]:
        return self.context.search_metadata(key=key, value=value, limit=limit)

    def search_full_text(self, query: str, limit: int = 20) -> list[SearchResult]:
        return self.context.search_full_text(query, limit=limit)

    def get_dependencies(
        self,
        target: NodeRef | str,
        depth: int = 1,
        edge_types: list[str] | None = None,
    ) -> list[DependencyEdge]:
        return self.context.get_dependencies(target, depth=depth, edge_types=edge_types)

    def get_usages(
        self,
        target: NodeRef | str,
        depth: int = 1,
        edge_types: list[str] | None = None,
    ) -> list[DependencyEdge]:
        return self.context.get_usages(target, depth=depth, edge_types=edge_types)

    def close(self) -> None:
        self.store.close()
