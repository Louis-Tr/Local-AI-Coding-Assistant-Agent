"""
Create lexical documents from extracted file structures.
"""

from __future__ import annotations

from ..models import LexicalDocument
from ..utils.hashing import stable_id
from ..utils.tokenization import tokenize


class LexicalDocumentBuilder:
    def build(self, file_structures: list[object]) -> list[LexicalDocument]:
        documents: list[LexicalDocument] = []

        for file_structure in file_structures:
            symbols = getattr(file_structure, "symbols", [])
            chunks = getattr(file_structure, "chunks", [])
            imports = getattr(file_structure, "imports", [])
            docs = getattr(file_structure, "docs", [])

            for symbol in symbols:
                documents.append(
                    self._build_symbol_doc(file_structure, symbol, imports, docs)
                )

            for chunk in chunks:
                documents.append(self._build_chunk_doc(file_structure, chunk))

        return documents

    def _build_symbol_doc(
        self, file_structure, symbol, imports, docs
    ) -> LexicalDocument:
        related_docs = [
            d.text for d in docs if getattr(d, "symbol_id", None) == symbol.id
        ]
        import_sources = [imp.source for imp in imports]
        title = f"{symbol.kind} {symbol.name}"
        body_parts = [
            file_structure.file_path,
            symbol.name,
            symbol.kind,
            symbol.signature or "",
            " ".join(import_sources),
            "\n".join(related_docs),
        ]
        body = "\n".join(part for part in body_parts if part)
        fields = {
            "symbol_name": symbol.name,
            "path": file_structure.file_path,
            "file_name": file_structure.file_path.split("/")[-1],
            "language": self._infer_language(file_structure.file_path),
            "signature": symbol.signature or "",
            "kind": symbol.kind,
        }
        return LexicalDocument(
            id=stable_id("lexical", file_structure.file_path, symbol.id),
            file_path=file_structure.file_path,
            symbol_id=symbol.id,
            title=title,
            body=body,
            tokens=self._tokenize_fields(title, body, fields),
            fields=fields,
        )

    def _build_chunk_doc(self, file_structure, chunk) -> LexicalDocument:
        title = f"{chunk.chunk_type} {chunk.id}"
        body = chunk.text
        fields = {
            "path": file_structure.file_path,
            "file_name": file_structure.file_path.split("/")[-1],
            "language": self._infer_language(file_structure.file_path),
            "chunk_type": chunk.chunk_type,
        }
        return LexicalDocument(
            id=stable_id("lexical", file_structure.file_path, chunk.id),
            file_path=file_structure.file_path,
            symbol_id=getattr(chunk, "symbol_id", None),
            title=title,
            body=body,
            tokens=self._tokenize_fields(title, body, fields),
            fields=fields,
        )

    def _tokenize_fields(
        self, title: str, body: str, fields: dict[str, object]
    ) -> list[str]:
        serial = "\n".join(
            [title, body] + [f"{key}:{value}" for key, value in fields.items()]
        )
        return tokenize(serial)

    def _infer_language(self, file_path: str) -> str:
        if "." not in file_path:
            return "unknown"
        suffix = file_path.rsplit(".", 1)[-1].lower()
        mapping = {
            "py": "python",
            "ts": "typescript",
            "tsx": "typescript",
            "js": "javascript",
            "jsx": "javascript",
            "java": "java",
        }
        return mapping.get(suffix, suffix)
