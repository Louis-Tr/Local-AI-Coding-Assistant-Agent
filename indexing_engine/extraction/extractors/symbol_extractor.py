"""
Extract structural symbols.
"""

from __future__ import annotations

import ast
import re

from ..models import ParsedFile, SymbolRecord
from ..normalizers.symbol_normalizer import SymbolNormalizer


class SymbolExtractor:
    def __init__(self, symbol_normalizer: SymbolNormalizer | None = None) -> None:
        self._symbol_normalizer = symbol_normalizer or SymbolNormalizer()

    def extract(self, parsed_file: ParsedFile) -> list[SymbolRecord]:
        if parsed_file.language == "python":
            return self._extract_python_symbols(parsed_file)
        return self._extract_text_symbols(parsed_file)

    def _extract_python_symbols(self, parsed_file: ParsedFile) -> list[SymbolRecord]:
        if parsed_file.ast is None:
            try:
                tree = ast.parse(parsed_file.source_text)
            except SyntaxError:
                return self._extract_text_symbols(parsed_file)
        else:
            tree = parsed_file.ast

        symbols: list[SymbolRecord] = []

        class Visitor(ast.NodeVisitor):
            def __init__(self, outer: "SymbolExtractor") -> None:
                self.outer = outer
                self.stack: list[SymbolRecord] = []
                self.found: list[SymbolRecord] = []

            def visit_ClassDef(self, node: ast.ClassDef) -> None:
                parent_id = self.stack[-1].id if self.stack else None
                record = self.outer._build_symbol(
                    parsed_file=parsed_file,
                    name=node.name,
                    kind="class",
                    parent_symbol_id=parent_id,
                    signature=f"class {node.name}",
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                )
                self.found.append(record)
                self.stack.append(record)
                self.generic_visit(node)
                self.stack.pop()

            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                self._visit_function_like(node, "function")

            def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
                self._visit_function_like(node, "function")

            def _visit_function_like(self, node, default_kind: str) -> None:
                kind = (
                    "method"
                    if self.stack and self.stack[-1].kind == "class"
                    else default_kind
                )
                parent_id = self.stack[-1].id if self.stack else None
                record = self.outer._build_symbol(
                    parsed_file=parsed_file,
                    name=node.name,
                    kind=kind,
                    parent_symbol_id=parent_id,
                    signature=self.outer._build_python_signature(node),
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                )
                self.found.append(record)
                self.stack.append(record)
                self.generic_visit(node)
                self.stack.pop()

        visitor = Visitor(self)
        visitor.visit(tree)
        symbols.extend(visitor.found)
        symbols.sort(key=lambda s: (s.start_line, s.end_line, s.name))
        return symbols

    def _extract_text_symbols(self, parsed_file: ParsedFile) -> list[SymbolRecord]:
        symbols: list[SymbolRecord] = []
        lines = parsed_file.source_text.splitlines()

        patterns = [
            (r"^\s*class\s+([A-Za-z_]\w*)", "class"),
            (r"^\s*def\s+([A-Za-z_]\w*)\s*\(", "function"),
            (r"^\s*function\s+([A-Za-z_]\w*)\s*\(", "function"),
            (r"^\s*(?:const|let|var)\s+([A-Za-z_]\w*)\s*=\s*\(", "function"),
            (
                r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)\s*\(",
                "function",
            ),
        ]

        for idx, line in enumerate(lines, start=1):
            for pattern, kind in patterns:
                match = re.search(pattern, line)
                if match:
                    name = match.group(1)
                    symbols.append(
                        self._build_symbol(
                            parsed_file=parsed_file,
                            name=name,
                            kind=kind,
                            parent_symbol_id=None,
                            signature=line.strip(),
                            start_line=idx,
                            end_line=idx,
                        )
                    )
                    break

        return symbols

    def _build_symbol(
        self,
        parsed_file: ParsedFile,
        name: str,
        kind: str,
        parent_symbol_id: str | None,
        signature: str | None,
        start_line: int,
        end_line: int,
    ) -> SymbolRecord:
        symbol_id = self._symbol_normalizer.build_symbol_id(
            file_path=parsed_file.path,
            name=name,
            kind=kind,
            parent_symbol_id=parent_symbol_id,
        )
        return SymbolRecord(
            id=symbol_id,
            name=name,
            kind=kind,
            file_path=parsed_file.path,
            parent_symbol_id=parent_symbol_id,
            signature=signature,
            start_line=start_line,
            end_line=end_line,
        )

    def _build_python_signature(self, node) -> str:
        args = []
        for arg in getattr(node.args, "args", []):
            args.append(arg.arg)
        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        return f"{prefix} {node.name}({', '.join(args)})"
