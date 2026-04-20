"""
Optional Tree-sitter parser.

Notes:
- This parser is best-effort in V1.
- If tree-sitter or grammar bindings are unavailable, it returns ast=None
  and records a parse error instead of failing the pipeline.
"""

from __future__ import annotations

from .base_parser import BaseParser
from ..models import ParsedFile


class TreeSitterParser(BaseParser):
    parser_kind = "tree_sitter"

    def __init__(self, grammar_loaders: dict[str, object] | None = None) -> None:
        self._grammar_loaders = grammar_loaders or {}

    def parse(self, file_record) -> ParsedFile:
        source_text = self._read_source(file_record.absolute_path)
        errors: list[str] = []

        try:
            ast_tree = self._build_tree(source_text, file_record.language)
        except Exception as exc:  # noqa: BLE001
            ast_tree = None
            errors.append(str(exc))

        return ParsedFile(
            path=file_record.path,
            language=file_record.language,
            source_text=source_text,
            ast=ast_tree,
            parser_kind=self.parser_kind,
            parse_errors=errors,
        )

    def _get_language(self, language: str):
        loader = self._grammar_loaders.get(language.casefold())
        if loader is None:
            raise ValueError(
                f"no tree-sitter grammar loader registered for: {language}"
            )
        return loader()

    def _build_tree(self, source_text: str, language: str):
        # Deliberately minimal in V1.
        # Plug real tree-sitter language bindings here later.
        raise NotImplementedError(
            f"tree-sitter parsing not configured yet for language: {language}"
        )
