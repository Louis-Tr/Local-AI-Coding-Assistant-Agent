"""
Text-only fallback parser.
"""

from __future__ import annotations

from .base_parser import BaseParser
from ..models import ParsedFile


class FallbackTextParser(BaseParser):
    parser_kind = "fallback_text"

    def parse(self, file_record) -> ParsedFile:
        source_text = self._read_source(file_record.absolute_path)
        return ParsedFile(
            path=file_record.path,
            language=file_record.language,
            source_text=source_text,
            ast=None,
            parser_kind=self.parser_kind,
            parse_errors=[],
        )
