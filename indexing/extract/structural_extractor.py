from __future__ import annotations

import logging
from dataclasses import replace
from indexing.scanner.models import FileRecord
from .base import FileExtractor
from .models import ExtractedFileFacts, ExtractionStats
from .python_extractor import PythonExtractor
from .regex_extractor import RegexExtractor

logger = logging.getLogger(__name__)


class StructuralExtractor:
    """Extract layer facade.

    Boundary:
    - accepts FileRecord + content
    - emits deterministic file-local facts
    - does not resolve cross-file links
    - does not write SQLite
    """

    def __init__(self, extractors_by_language: dict[str, FileExtractor] | None = None) -> None:
        self.python_extractor = PythonExtractor()
        self.regex_extractor = RegexExtractor()
        self.extractors_by_language = extractors_by_language or {
            "python": self.python_extractor,
        }

    def extract_file(self, file_record: FileRecord, content: str) -> ExtractedFileFacts:
        logger.info(
            "Structural extraction dispatch file=%s language=%s size=%s hash=%s",
            file_record.path,
            file_record.language,
            file_record.size_bytes,
            file_record.content_hash,
        )
        extractor = self.extractors_by_language.get(file_record.language or "", self.regex_extractor)
        try:
            facts = extractor.extract(file_record, content)
        except Exception as exc:  # protect build coordinator from one-file failure
            logger.exception("Structural extraction failed file=%s language=%s", file_record.path, file_record.language)
            warning = f"Extraction failed {file_record.path}: {exc}"
            facts = ExtractedFileFacts(
                file_path=file_record.path,
                language=file_record.language,
                content_hash=file_record.content_hash,
                warnings=(warning,),
                stats=ExtractionStats(warnings=1),
            )
        logger.info(
            "Structural extraction result file=%s symbols=%s imports=%s calls=%s routes=%s contracts=%s warnings=%s",
            facts.file_path,
            facts.stats.symbols,
            facts.stats.imports,
            facts.stats.calls,
            facts.stats.routes,
            facts.stats.contracts,
            facts.stats.warnings,
        )
        return facts

    def extract_files(self, file_contents: dict[FileRecord, str]) -> tuple[ExtractedFileFacts, ...]:
        logger.info("Batch structural extraction started files=%s", len(file_contents))
        results: list[ExtractedFileFacts] = []
        totals = ExtractionStats()
        for idx, (file_record, content) in enumerate(file_contents.items(), start=1):
            logger.debug("Batch structural extraction progress index=%s total=%s file=%s", idx, len(file_contents), file_record.path)
            facts = self.extract_file(file_record, content)
            results.append(facts)
            totals = replace(
                totals,
                symbols=totals.symbols + facts.stats.symbols,
                imports=totals.imports + facts.stats.imports,
                calls=totals.calls + facts.stats.calls,
                routes=totals.routes + facts.stats.routes,
                contracts=totals.contracts + facts.stats.contracts,
                fields=totals.fields + facts.stats.fields,
                warnings=totals.warnings + facts.stats.warnings,
            )
        logger.info(
            "Batch structural extraction completed files=%s symbols=%s imports=%s calls=%s routes=%s contracts=%s fields=%s warnings=%s",
            len(results), totals.symbols, totals.imports, totals.calls, totals.routes, totals.contracts, totals.fields, totals.warnings,
        )
        return tuple(sorted(results, key=lambda item: item.file_path))
