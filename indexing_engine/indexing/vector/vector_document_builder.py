"""
Create semantic documents to embed.
"""

from __future__ import annotations

from ..models import VectorDocument
from ..utils.hashing import stable_id


class VectorDocumentBuilder:
    def build(self, file_structures: list[object]) -> list[VectorDocument]:
        documents: list[VectorDocument] = []

        for file_structure in file_structures:
            chunks = getattr(file_structure, "chunks", [])
            symbols = {
                symbol.id: symbol for symbol in getattr(file_structure, "symbols", [])
            }

            for chunk in chunks:
                if chunk.chunk_type in {"symbol", "subblock", "file_summary_seed"}:
                    documents.append(
                        self._build_chunk_vector_doc(file_structure, chunk, symbols)
                    )

        return documents

    def _build_symbol_vector_doc(self, file_structure, symbol) -> VectorDocument:
        text = "\n".join(
            part
            for part in [
                file_structure.file_path,
                symbol.kind,
                symbol.name,
                symbol.signature or "",
            ]
            if part
        )
        return VectorDocument(
            id=stable_id("vector", file_structure.file_path, symbol.id),
            file_path=file_structure.file_path,
            symbol_id=symbol.id,
            text=text,
            embedding=None,
            metadata={"kind": symbol.kind},
        )

    def _build_chunk_vector_doc(
        self, file_structure, chunk, symbols: dict[str, object]
    ) -> VectorDocument:
        symbol = (
            symbols.get(chunk.symbol_id) if getattr(chunk, "symbol_id", None) else None
        )
        prefix = []
        if symbol is not None:
            prefix.extend([symbol.kind, symbol.name, symbol.signature or ""])
        text = "\n".join(
            part for part in [file_structure.file_path, *prefix, chunk.text] if part
        )
        return VectorDocument(
            id=stable_id("vector", file_structure.file_path, chunk.id),
            file_path=file_structure.file_path,
            symbol_id=getattr(chunk, "symbol_id", None),
            text=text,
            embedding=None,
            metadata={"chunk_type": chunk.chunk_type},
        )
