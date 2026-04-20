"""
Build graph nodes and edges from file structures.
"""

from __future__ import annotations

from ..models import GraphEdge, GraphNode


class GraphBuilder:
    def build(
        self, file_structures: list[object]
    ) -> tuple[list[GraphNode], list[GraphEdge]]:
        nodes: list[GraphNode] = []
        edges: list[GraphEdge] = []

        nodes.extend(self._build_file_nodes(file_structures))
        nodes.extend(self._build_symbol_nodes(file_structures))
        edges.extend(self._build_contains_edges(file_structures))
        edges.extend(self._build_import_edges(file_structures))
        edges.extend(self._build_call_edges(file_structures))
        edges.extend(self._build_inheritance_edges(file_structures))

        return nodes, edges

    def _build_file_nodes(self, file_structures: list[object]) -> list[GraphNode]:
        return [
            GraphNode(
                id=file_structure.file_path,
                kind="file",
                name=file_structure.file_path.split("/")[-1],
                file_path=file_structure.file_path,
                metadata={},
            )
            for file_structure in file_structures
        ]

    def _build_symbol_nodes(self, file_structures: list[object]) -> list[GraphNode]:
        nodes: list[GraphNode] = []
        for file_structure in file_structures:
            for symbol in getattr(file_structure, "symbols", []):
                nodes.append(
                    GraphNode(
                        id=symbol.id,
                        kind="symbol",
                        name=symbol.name,
                        file_path=file_structure.file_path,
                        metadata={"symbol_kind": symbol.kind},
                    )
                )
        return nodes

    def _build_contains_edges(self, file_structures: list[object]) -> list[GraphEdge]:
        edges: list[GraphEdge] = []
        for file_structure in file_structures:
            for symbol in getattr(file_structure, "symbols", []):
                edges.append(
                    GraphEdge(
                        source=file_structure.file_path,
                        target=symbol.id,
                        kind="contains",
                        weight=1.0,
                    )
                )
                edges.append(
                    GraphEdge(
                        source=symbol.id,
                        target=file_structure.file_path,
                        kind="defined_in",
                        weight=1.0,
                    )
                )
        return edges

    def _build_import_edges(self, file_structures: list[object]) -> list[GraphEdge]:
        edges: list[GraphEdge] = []
        for file_structure in file_structures:
            for item in getattr(file_structure, "imports", []):
                edges.append(
                    GraphEdge(
                        source=file_structure.file_path,
                        target=item.source,
                        kind="imports",
                        weight=1.0,
                    )
                )
        return edges

    def _build_call_edges(self, file_structures: list[object]) -> list[GraphEdge]:
        edges: list[GraphEdge] = []
        for file_structure in file_structures:
            for item in getattr(file_structure, "calls", []):
                edges.append(
                    GraphEdge(
                        source=item.caller_symbol_id or file_structure.file_path,
                        target=item.callee_name,
                        kind="calls",
                        weight=1.0,
                    )
                )
        return edges

    def _build_inheritance_edges(
        self, file_structures: list[object]
    ) -> list[GraphEdge]:
        edges: list[GraphEdge] = []
        for file_structure in file_structures:
            for item in getattr(file_structure, "inheritances", []):
                edges.append(
                    GraphEdge(
                        source=item.symbol_id,
                        target=item.base_name,
                        kind=item.relation_type,
                        weight=1.0,
                    )
                )
        return edges
