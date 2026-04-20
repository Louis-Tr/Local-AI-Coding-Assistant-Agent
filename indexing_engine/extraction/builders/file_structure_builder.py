"""
Assemble per-file structure output.
"""

from __future__ import annotations

from ..models import (
    CallRecord,
    DocRecord,
    FileStructure,
    ImportRecord,
    InheritanceRecord,
    ParsedFile,
    StructureChunk,
    SymbolRecord,
)


class FileStructureBuilder:
    def build(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
        imports: list[ImportRecord],
        calls: list[CallRecord],
        inheritances: list[InheritanceRecord],
        docs: list[DocRecord],
        chunks: list[StructureChunk],
    ) -> FileStructure:
        return FileStructure(
            file_path=parsed_file.path,
            symbols=symbols,
            imports=imports,
            calls=calls,
            inheritances=inheritances,
            docs=docs,
            chunks=chunks,
        )
