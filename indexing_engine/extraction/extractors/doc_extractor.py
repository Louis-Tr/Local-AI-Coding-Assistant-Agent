"""
Extract comments and docstrings.
"""

from __future__ import annotations

import ast

from ..models import DocRecord, ParsedFile, SymbolRecord


class DocExtractor:
    def extract(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[DocRecord]:
        docs: list[DocRecord] = []
        docs.extend(self._extract_module_docs(parsed_file))
        docs.extend(self._extract_leading_docs(parsed_file, symbols))
        return docs

    def _extract_module_docs(self, parsed_file: ParsedFile) -> list[DocRecord]:
        if parsed_file.language == "python":
            try:
                tree = parsed_file.ast or ast.parse(parsed_file.source_text)
                module_doc = ast.get_docstring(tree)
                if module_doc:
                    return [
                        DocRecord(
                            file_path=parsed_file.path,
                            symbol_id=None,
                            text=module_doc,
                            kind="module_doc",
                        )
                    ]
            except SyntaxError:
                pass

        # fallback: first comment block
        lines = parsed_file.source_text.splitlines()
        collected: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("#") or stripped.startswith("//"):
                collected.append(stripped.lstrip("#/ ").rstrip())
            elif stripped == "":
                if collected:
                    break
            else:
                break

        if collected:
            return [
                DocRecord(
                    file_path=parsed_file.path,
                    symbol_id=None,
                    text="\n".join(collected),
                    kind="module_comment",
                )
            ]
        return []

    def _extract_leading_docs(
        self,
        parsed_file: ParsedFile,
        symbols: list[SymbolRecord],
    ) -> list[DocRecord]:
        lines = parsed_file.source_text.splitlines()
        docs: list[DocRecord] = []

        symbol_by_line = {s.start_line: s for s in symbols}

        if parsed_file.language == "python":
            try:
                tree = parsed_file.ast or ast.parse(parsed_file.source_text)
                for node in ast.walk(tree):
                    if isinstance(
                        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                    ):
                        symbol = symbol_by_line.get(node.lineno)
                        if symbol is None:
                            continue
                        text = ast.get_docstring(node)
                        if text:
                            docs.append(
                                DocRecord(
                                    file_path=parsed_file.path,
                                    symbol_id=symbol.id,
                                    text=text,
                                    kind="docstring",
                                )
                            )
            except SyntaxError:
                pass

        # lightweight leading comment fallback
        for symbol in symbols:
            idx = symbol.start_line - 2
            collected: list[str] = []
            while idx >= 0:
                stripped = lines[idx].strip()
                if stripped.startswith("#") or stripped.startswith("//"):
                    collected.append(stripped.lstrip("#/ ").rstrip())
                    idx -= 1
                    continue
                if stripped == "" and collected:
                    idx -= 1
                    continue
                break

            if collected:
                docs.append(
                    DocRecord(
                        file_path=parsed_file.path,
                        symbol_id=symbol.id,
                        text="\n".join(reversed(collected)),
                        kind="leading_comment",
                    )
                )

        return docs
