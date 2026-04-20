"""
Text-only fallback parser.
"""

from __future__ import annotations

import ast

from .base_parser import BaseParser
from ..models import ParsedFile


class FallbackTextParser(BaseParser):
    parser_kind = "fallback_text"

    def parse(self, file_record) -> ParsedFile:
        source_text = self._read_source(file_record.absolute_path)
        ast_tree = None
        parse_errors: list[str] = []

        if file_record.language == "python":
            try:
                ast_tree = ast.parse(source_text)
            except SyntaxError as exc:
                parse_errors.append(str(exc))

        return ParsedFile(
            path=file_record.path,
            language=file_record.language,
            source_text=source_text,
            ast=ast_tree,
            parser_kind=self.parser_kind,
            parse_errors=parse_errors,
        )
