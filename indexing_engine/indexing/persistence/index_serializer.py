"""
Serializer helpers for saving index backends.
"""

from __future__ import annotations


class IndexSerializer:
    def save_lexical(self, index, path: str) -> None:
        index.save(path)

    def save_vector(self, index, path: str) -> None:
        index.save(path)

    def save_graph(self, store, path: str) -> None:
        if hasattr(store, "_nodes") and hasattr(store, "_edges"):
            store.save(list(store._nodes.values()), list(store._edges), path)
        else:
            raise ValueError("graph store does not expose in-memory nodes/edges")

    def save_summary(self, index, path: str) -> None:
        index.save(path)

    def save_metadata(self, store, path: str) -> None:
        store.save(store._records, path)
