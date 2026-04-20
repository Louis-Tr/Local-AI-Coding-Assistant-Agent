"""
Data models for the structural extraction layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True, frozen=True)
class ParsedFile:
    path: str
    language: str
    source_text: str
    ast: Any | None
    parser_kind: str
    parse_errors: list[str] = field(default_factory=list)


@dataclass(slots=True, frozen=True)
class SymbolRecord:
    id: str
    name: str
    kind: str
    file_path: str
    parent_symbol_id: str | None
    signature: str | None
    start_line: int
    end_line: int


@dataclass(slots=True, frozen=True)
class ImportRecord:
    file_path: str
    source: str
    imported_name: str | None
    alias: str | None
    kind: str


@dataclass(slots=True, frozen=True)
class CallRecord:
    file_path: str
    caller_symbol_id: str | None
    callee_name: str
    start_line: int
    end_line: int


@dataclass(slots=True, frozen=True)
class InheritanceRecord:
    file_path: str
    symbol_id: str
    base_name: str
    relation_type: str


@dataclass(slots=True, frozen=True)
class DocRecord:
    file_path: str
    symbol_id: str | None
    text: str
    kind: str


@dataclass(slots=True, frozen=True)
class StructureChunk:
    id: str
    file_path: str
    symbol_id: str | None
    chunk_type: str
    text: str
    start_line: int
    end_line: int


@dataclass(slots=True, frozen=True)
class FileStructure:
    file_path: str
    symbols: list[SymbolRecord] = field(default_factory=list)
    imports: list[ImportRecord] = field(default_factory=list)
    calls: list[CallRecord] = field(default_factory=list)
    inheritances: list[InheritanceRecord] = field(default_factory=list)
    docs: list[DocRecord] = field(default_factory=list)
    chunks: list[StructureChunk] = field(default_factory=list)


@dataclass(slots=True, frozen=True)
class ExtractionResult:
    files: list[FileStructure] = field(default_factory=list)
    symbol_count: int = 0
    relation_count: int = 0
