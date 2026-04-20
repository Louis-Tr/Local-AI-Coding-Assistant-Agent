"""
Build structural chunks from extracted structure.
"""

from __future__ import annotations

from ..models import DocRecord, ParsedFile, StructureChunk, SymbolRecord
from ..utils.text_utils import get_line_range_text


class ChunkBuilder:
    def build(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
        docs: list[DocRecord],
    ) -> list[StructureChunk]:
        chunks: list[StructureChunk] = []

        for symbol in symbols:
            chunks.append(self._build_symbol_chunk(parsed_file, symbol, docs))
            chunks.extend(self._build_subblock_chunks(parsed_file, symbol))

        chunks.append(self._build_file_summary_seed_chunk(parsed_file, symbols, docs))
        return chunks

    def _build_symbol_chunk(
        self,
        parsed_file: ParsedFile,
        symbol: SymbolRecord,
        docs: list[DocRecord],
    ) -> StructureChunk:
        text = get_line_range_text(
            parsed_file.source_text, symbol.start_line, symbol.end_line
        )
        related_docs = [d.text for d in docs if d.symbol_id == symbol.id]
        if related_docs:
            text = "\n".join(related_docs) + "\n\n" + text

        return StructureChunk(
            id=f"{symbol.id}:symbol",
            file_path=parsed_file.path,
            symbol_id=symbol.id,
            chunk_type="symbol",
            text=text,
            start_line=symbol.start_line,
            end_line=symbol.end_line,
        )

    def _build_subblock_chunks(
        self,
        parsed_file: ParsedFile,
        symbol: SymbolRecord,
    ) -> list[StructureChunk]:
        span = symbol.end_line - symbol.start_line + 1
        if span <= 80:
            return []

        mid = symbol.start_line + span // 2
        return [
            StructureChunk(
                id=f"{symbol.id}:subblock:1",
                file_path=parsed_file.path,
                symbol_id=symbol.id,
                chunk_type="subblock",
                text=get_line_range_text(
                    parsed_file.source_text, symbol.start_line, mid
                ),
                start_line=symbol.start_line,
                end_line=mid,
            ),
            StructureChunk(
                id=f"{symbol.id}:subblock:2",
                file_path=parsed_file.path,
                symbol_id=symbol.id,
                chunk_type="subblock",
                text=get_line_range_text(
                    parsed_file.source_text, mid + 1, symbol.end_line
                ),
                start_line=mid + 1,
                end_line=symbol.end_line,
            ),
        ]

    def _build_file_summary_seed_chunk(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
        docs: list[DocRecord],
    ) -> StructureChunk:
        lines = [
            f"file: {parsed_file.path}",
            f"language: {parsed_file.language}",
            f"parser_kind: {parsed_file.parser_kind}",
            f"symbols: {len(symbols)}",
            f"docs: {len(docs)}",
        ]
        for symbol in symbols:
            lines.append(
                f"- {symbol.kind} {symbol.name} [{symbol.start_line}-{symbol.end_line}]"
            )

        return StructureChunk(
            id=f"{parsed_file.path}:file_summary_seed",
            file_path=parsed_file.path,
            symbol_id=None,
            chunk_type="file_summary_seed",
            text="\n".join(lines),
            start_line=1,
            end_line=max(1, len(parsed_file.source_text.splitlines())),
        )
