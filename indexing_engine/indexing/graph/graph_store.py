"""
JSON-backed graph store with basic traversal.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from dataclasses import asdict

from ..models import GraphEdge, GraphNode


class GraphStore:
    def __init__(self) -> None:
        self._nodes: dict[str, GraphNode] = {}
        self._edges: list[GraphEdge] = []
        self._adjacency: dict[str, list[str]] = defaultdict(list)

    def save(
        self,
        nodes: list[GraphNode],
        edges: list[GraphEdge],
        path: str | None = None,
    ) -> None:
        self._nodes = {node.id: node for node in nodes}
        self._edges = list(edges)
        self._rebuild_adjacency()

        if path is not None:
            payload = {
                "nodes": [asdict(node) for node in nodes],
                "edges": [asdict(edge) for edge in edges],
            }
            with open(path, "w", encoding="utf-8") as file_obj:
                json.dump(payload, file_obj, ensure_ascii=False, indent=2)

    def load(self, path: str) -> None:
        with open(path, "r", encoding="utf-8") as file_obj:
            payload = json.load(file_obj)
        nodes = [GraphNode(**item) for item in payload.get("nodes", [])]
        edges = [GraphEdge(**item) for item in payload.get("edges", [])]
        self.save(nodes, edges)

    def neighbors(self, node_id: str, depth: int = 1) -> list[str]:
        if depth <= 0 or node_id not in self._nodes and node_id not in self._adjacency:
            return []

        visited = {node_id}
        queue = deque([(node_id, 0)])
        result: list[str] = []

        while queue:
            current, current_depth = queue.popleft()
            if current_depth >= depth:
                continue
            for neighbor in self._adjacency.get(current, []):
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                result.append(neighbor)
                queue.append((neighbor, current_depth + 1))

        return result

    def edges_by_type(self, kind: str) -> list[GraphEdge]:
        return [edge for edge in self._edges if edge.kind == kind]

    def _rebuild_adjacency(self) -> None:
        self._adjacency = defaultdict(list)
        for edge in self._edges:
            self._adjacency[edge.source].append(edge.target)

    def get_node(self, node_id: str):
        return self._nodes.get(node_id)

    def get_neighbors(self, node_id: str, depth: int = 1):
        ...
