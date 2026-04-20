"""
Public orchestration service for structural extraction.
"""

from __future__ import annotations

from .builders.file_structure_builder import FileStructureBuilder
from .interfaces import (
    CallExtractorProtocol,
    ChunkBuilderProtocol,
    DocExtractorProtocol,
    ImportExtractorProtocol,
    InheritanceExtractorProtocol,
    LanguageRegistryProtocol,
    SymbolExtractorProtocol,
)
from .models import ExtractionResult, FileStructure


class ExtractionService:
    def __init__(
        self,
        language_registry: LanguageRegistryProtocol,
        symbol_extractor: SymbolExtractorProtocol,
        import_extractor: ImportExtractorProtocol,
        call_extractor: CallExtractorProtocol,
        inheritance_extractor: InheritanceExtractorProtocol,
        doc_extractor: DocExtractorProtocol,
        chunk_builder: ChunkBuilderProtocol,
        file_structure_builder: FileStructureBuilder | None = None,
    ) -> None:
        self._language_registry = language_registry
        self._symbol_extractor = symbol_extractor
        self._import_extractor = import_extractor
        self._call_extractor = call_extractor
        self._inheritance_extractor = inheritance_extractor
        self._doc_extractor = doc_extractor
        self._chunk_builder = chunk_builder
        self._file_structure_builder = file_structure_builder or FileStructureBuilder()

    def run(self, file_records: list) -> ExtractionResult:
        file_structures = [
            self._extract_file(file_record) for file_record in file_records
        ]

        return ExtractionResult(
            files=file_structures,
            symbol_count=sum(len(f.symbols) for f in file_structures),
            relation_count=sum(
                len(f.imports) + len(f.calls) + len(f.inheritances)
                for f in file_structures
            ),
        )

    def _extract_file(self, file_record) -> FileStructure:
        parser = self._language_registry.get_parser(file_record.language)
        parsed_file = parser.parse(file_record)

        symbols = self._symbol_extractor.extract(parsed_file)
        imports = self._import_extractor.extract(parsed_file)
        calls = self._call_extractor.extract(parsed_file, symbols)
        inheritances = self._inheritance_extractor.extract(parsed_file, symbols)
        docs = self._doc_extractor.extract(parsed_file, symbols)
        chunks = self._chunk_builder.build(parsed_file, symbols, docs)

        return self._file_structure_builder.build(
            parsed_file=parsed_file,
            symbols=symbols,
            imports=imports,
            calls=calls,
            inheritances=inheritances,
            docs=docs,
            chunks=chunks,
        )
