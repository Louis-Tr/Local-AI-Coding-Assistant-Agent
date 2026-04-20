"""
Protocols for the structural extraction layer.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .models import (
    ParsedFile,
    SymbolRecord,
    ImportRecord,
    CallRecord,
    InheritanceRecord,
    DocRecord,
    StructureChunk,
    FileStructure,
)


@runtime_checkable
class ParserProtocol(Protocol):
    def parse(self, file_record) -> ParsedFile: ...


@runtime_checkable
class SymbolExtractorProtocol(Protocol):
    def extract(self, parsed_file: ParsedFile) -> list[SymbolRecord]: ...


@runtime_checkable
class ImportExtractorProtocol(Protocol):
    def extract(self, parsed_file: ParsedFile) -> list[ImportRecord]: ...


@runtime_checkable
class CallExtractorProtocol(Protocol):
    def extract(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[CallRecord]: ...


@runtime_checkable
class InheritanceExtractorProtocol(Protocol):
    def extract(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[InheritanceRecord]: ...


@runtime_checkable
class DocExtractorProtocol(Protocol):
    def extract(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[DocRecord]: ...


@runtime_checkable
class ChunkBuilderProtocol(Protocol):
    def build(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
        docs: list[DocRecord],
    ) -> list[StructureChunk]: ...


@runtime_checkable
class LanguageRegistryProtocol(Protocol):
    def register(self, language: str, parser: ParserProtocol) -> None: ...
    def get_parser(self, language: str) -> ParserProtocol: ...
    def supports(self, language: str) -> bool: ...


@runtime_checkable
class FileStructureBuilderProtocol(Protocol):
    def build(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
        imports: list[ImportRecord],
        calls: list[CallRecord],
        inheritances: list[InheritanceRecord],
        docs: list[DocRecord],
        chunks: list[StructureChunk],
    ) -> FileStructure: ...
