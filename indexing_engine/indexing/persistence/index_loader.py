"""
Centralized index loading helpers.
"""

from __future__ import annotations

from ..graph.graph_store import GraphStore
from ..lexical.bm25_index import BM25Index
from ..metadata.metadata_store import MetadataStore
from ..summary.summary_index import SummaryIndex
from ..vector.vector_index import VectorIndex


class IndexLoader:
    def load_lexical(self, path: str) -> BM25Index:
        index = BM25Index()
        index.load(path)
        return index

    def load_vector(self, path: str) -> VectorIndex:
        index = VectorIndex()
        index.load(path)
        return index

    def load_graph(self, path: str) -> GraphStore:
        store = GraphStore()
        store.load(path)
        return store

    def load_summary(self, path: str) -> SummaryIndex:
        index = SummaryIndex()
        index.load(path)
        return index

    def load_metadata(self, path: str) -> MetadataStore:
        store = MetadataStore()
        store.load(path)
        return store
