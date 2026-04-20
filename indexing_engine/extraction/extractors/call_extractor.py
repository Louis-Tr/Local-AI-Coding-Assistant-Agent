"""
Extract call relationships.
"""

from __future__ import annotations

import ast
import re

from ..models import CallRecord, ParsedFile, SymbolRecord
from ..utils.node_utils import get_ast_name


class CallExtractor:
    def extract(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[CallRecord]:
        if parsed_file.language == "python":
            return self._extract_python_calls(parsed_file, symbols)
        return self._extract_text_calls(parsed_file, symbols)

    def _extract_python_calls(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[CallRecord]:
        try:
            tree = parsed_file.ast or ast.parse(parsed_file.source_text)
        except SyntaxError:
            return self._extract_text_calls(parsed_file, symbols)

        records: list[CallRecord] = []

        class Visitor(ast.NodeVisitor):
            def __init__(self, outer: "CallExtractor") -> None:
                self.outer = outer
                self.records: list[CallRecord] = []
                self.current_symbol_id: str | None = None

            def visit_ClassDef(self, node: ast.ClassDef) -> None:
                self.generic_visit(node)

            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                previous = self.current_symbol_id
                self.current_symbol_id = self.outer._find_enclosing_symbol(
                    symbols, node.lineno, getattr(node, "end_lineno", node.lineno)
                )
                self.generic_visit(node)
                self.current_symbol_id = previous

            def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
                self.visit_FunctionDef(node)

            def visit_Call(self, node: ast.Call) -> None:
                callee_name = get_ast_name(node.func)
                if callee_name:
                    self.records.append(
                        CallRecord(
                            file_path=parsed_file.path,
                            caller_symbol_id=self.current_symbol_id,
                            callee_name=callee_name,
                            start_line=getattr(node, "lineno", 0),
                            end_line=getattr(
                                node, "end_lineno", getattr(node, "lineno", 0)
                            ),
                        )
                    )
                self.generic_visit(node)

        visitor = Visitor(self)
        visitor.visit(tree)
        return visitor.records

    def _extract_text_calls(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[CallRecord]:
        records: list[CallRecord] = []
        call_pattern = re.compile(r"\b([A-Za-z_]\w*)\s*\(")

        for idx, line in enumerate(parsed_file.source_text.splitlines(), start=1):
            for match in call_pattern.finditer(line):
                name = match.group(1)
                if name in {
                    "if",
                    "for",
                    "while",
                    "switch",
                    "return",
                    "function",
                    "def",
                    "class",
                }:
                    continue
                records.append(
                    CallRecord(
                        file_path=parsed_file.path,
                        caller_symbol_id=self._find_enclosing_symbol(symbols, idx, idx),
                        callee_name=name,
                        start_line=idx,
                        end_line=idx,
                    )
                )
        return records

    def _find_enclosing_symbol(
        self,
        symbols: list[SymbolRecord],
        start_line: int,
        end_line: int,
    ) -> str | None:
        candidates = [
            s for s in symbols if s.start_line <= start_line and s.end_line >= end_line
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda s: (s.end_line - s.start_line, s.start_line))
        return candidates[0].id
