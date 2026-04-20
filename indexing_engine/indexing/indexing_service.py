"""
Public orchestration service for full index construction.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from .builders.index_input_builder import IndexInputBuilder
from .index_manifest import IndexManifest
from .models import (
    IndexBuildResult,
    IndexStats,
    MetadataRecord,
)
from .utils.hashing import stable_id


class IndexingService:
    def __init__(
        self,
        lexical_doc_builder,
        lexical_index,
        vector_doc_builder,
        embedding_provider,
        vector_index,
        graph_builder,
        graph_store,
        summary_doc_builder,
        summary_index,
        metadata_store,
        index_input_builder: IndexInputBuilder | None = None,
    ) -> None:
        self._lexical_doc_builder = lexical_doc_builder
        self._lexical_index = lexical_index
        self._vector_doc_builder = vector_doc_builder
        self._embedding_provider = embedding_provider
        self._vector_index = vector_index
        self._graph_builder = graph_builder
        self._graph_store = graph_store
        self._summary_doc_builder = summary_doc_builder
        self._summary_index = summary_index
        self._metadata_store = metadata_store
        self._index_input_builder = index_input_builder or IndexInputBuilder()

    def build(
        self, extraction_result, output_dir: str, repo_id: str = "repo"
    ) -> IndexBuildResult:
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        index_input = self._index_input_builder.build(extraction_result)

        lexical_path = str(output_path / "lexical_index.json")
        vector_path = str(output_path / "vector_index.json")
        graph_path = str(output_path / "graph_store.json")
        summary_path = str(output_path / "summary_index.json")
        metadata_path = str(output_path / "metadata_store.json")
        manifest_path = str(output_path / "index_manifest.json")

        lexical_docs = self._build_lexical(index_input.files, lexical_path)
        vector_docs = self._build_vector(index_input.files, vector_path)
        nodes, edges = self._build_graph(index_input.files, graph_path)
        summary_docs = self._build_summary(index_input.files, summary_path)
        metadata_records = self._build_metadata(index_input.files, metadata_path)

        stats = IndexStats(
            lexical_count=len(lexical_docs),
            vector_count=len(vector_docs),
            summary_count=len(summary_docs),
            graph_node_count=len(nodes),
            graph_edge_count=len(edges),
            metadata_count=len(metadata_records),
        )

        manifest = IndexManifest.build(
            repo_id=repo_id,
            stats=stats,
            storage_paths={
                "lexical": lexical_path,
                "vector": vector_path,
                "graph": graph_path,
                "summary": summary_path,
                "metadata": metadata_path,
            },
            embedding_model_name=self._embedding_provider.model_name(),
        )
        manifest.save(manifest_path)

        return IndexBuildResult(
            manifest_path=manifest_path,
            stats=stats,
        )

    def _build_lexical(self, file_structures: list[object], lexical_path: str):
        documents = self._lexical_doc_builder.build(file_structures)
        self._lexical_index.index(documents)
        self._lexical_index.save(lexical_path)
        return documents

    def _build_vector(self, file_structures: list[object], vector_path: str):
        documents = self._vector_doc_builder.build(file_structures)
        embeddings = self._embedding_provider.embed([doc.text for doc in documents])
        if len(embeddings) != len(documents):
            raise ValueError(
                "embedding provider returned a mismatched embedding count: "
                f"expected {len(documents)}, got {len(embeddings)}"
            )
        updated_docs = [
            replace(doc, embedding=embedding)
            for doc, embedding in zip(documents, embeddings, strict=True)
        ]
        self._vector_index.index(updated_docs)
        self._vector_index.save(vector_path)
        return updated_docs

    def _build_graph(self, file_structures: list[object], graph_path: str):
        nodes, edges = self._graph_builder.build(file_structures)
        self._graph_store.save(nodes, edges, graph_path)
        return nodes, edges

    def _build_summary(self, file_structures: list[object], summary_path: str):
        documents = self._summary_doc_builder.build(file_structures)
        self._summary_index.index(documents)
        self._summary_index.save(summary_path)
        return documents

    def _build_metadata(self, file_structures: list[object], metadata_path: str):
        records: list[MetadataRecord] = []
        for file_structure in file_structures:
            file_language = self._infer_language(file_structure.file_path)
            records.append(
                MetadataRecord(
                    id=stable_id("metadata", file_structure.file_path, "file"),
                    file_path=file_structure.file_path,
                    language=file_language,
                    symbol_kind=None,
                    tags=["file"],
                    symbol_id=None,
                )
            )
            for symbol in getattr(file_structure, "symbols", []):
                records.append(
                    MetadataRecord(
                        id=stable_id("metadata", file_structure.file_path, symbol.id),
                        file_path=file_structure.file_path,
                        language=file_language,
                        symbol_kind=symbol.kind,
                        tags=["symbol", symbol.kind],
                        symbol_id=symbol.id,
                    )
                )
        self._metadata_store.save(records, metadata_path)
        return records

    def _infer_language(self, file_path: str) -> str:
        if "." not in file_path:
            return "unknown"
        return file_path.rsplit(".", 1)[-1].lower()
