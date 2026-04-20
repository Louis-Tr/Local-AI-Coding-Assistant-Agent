"""
Extract inheritance relationships.
"""

from __future__ import annotations

import ast
import re

from ..models import InheritanceRecord, ParsedFile, SymbolRecord
from ..utils.node_utils import get_ast_name


class InheritanceExtractor:
    def extract(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[InheritanceRecord]:
        if parsed_file.language == "python":
            return self._extract_python_inheritance(parsed_file, symbols)
        return self._extract_text_inheritance(parsed_file, symbols)

    def _extract_python_inheritance(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[InheritanceRecord]:
        try:
            tree = parsed_file.ast or ast.parse(parsed_file.source_text)
        except SyntaxError:
            return self._extract_text_inheritance(parsed_file, symbols)

        symbol_by_line = {s.start_line: s for s in symbols if s.kind == "class"}
        records: list[InheritanceRecord] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                symbol = symbol_by_line.get(node.lineno)
                if symbol is None:
                    continue
                for base in node.bases:
                    base_name = get_ast_name(base)
                    if base_name:
                        records.append(
                            InheritanceRecord(
                                file_path=parsed_file.path,
                                symbol_id=symbol.id,
                                base_name=base_name,
                                relation_type="extends",
                            )
                        )
        return records

    def _extract_text_inheritance(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[InheritanceRecord]:
        records: list[InheritanceRecord] = []
        class_by_line = {s.start_line: s for s in symbols if s.kind == "class"}

        for idx, line in enumerate(parsed_file.source_text.splitlines(), start=1):
            match = re.search(
                r"class\s+([A-Za-z_]\w*)\s*(?:extends|implements)\s+([A-Za-z_]\w*)",
                line,
            )
            if not match:
                continue
            symbol = class_by_line.get(idx)
            if symbol is None:
                continue
            relation_type = "implements" if "implements" in line else "extends"
            records.append(
                InheritanceRecord(
                    file_path=parsed_file.path,
                    symbol_id=symbol.id,
                    base_name=match.group(2),
                    relation_type=relation_type,
                )
            )
        return records
