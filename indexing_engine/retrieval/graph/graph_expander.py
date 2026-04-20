"""Expand candidates through graph neighbors."""

from __future__ import annotations

from ..models import RetrievalCandidate


class GraphExpander:
    def __init__(self, graph_store) -> None:
        self._graph_store = graph_store

    def expand(self, seed_candidates, depth: int) -> list[RetrievalCandidate]:
        candidates = []

        for seed in seed_candidates:
            neighbors = self._graph_store.neighbors(seed.id, depth=depth)

            for node_id, score in neighbors:
                node = self._graph_store.get_node(node_id)
                if node is None:
                    continue

                candidates.append(
                    RetrievalCandidate(
                        id=node.id,
                        source_type="graph",
                        file_path=node.file_path,
                        symbol_id=(
                            node.metadata.get("symbol_id") if node.metadata else None
                        ),
                        text=node.name,
                        lexical_score=0.0,
                        vector_score=0.0,
                        summary_score=0.0,
                        graph_score=float(score),
                        final_score=0.0,
                        metadata=node.metadata or {},
                        reasons=["graph neighbor"],
                    )
                )

        return candidates
