"""
Extract import relationships.
"""

from __future__ import annotations

import ast
import re

from ..models import ImportRecord, ParsedFile


class ImportExtractor:
    def extract(self, parsed_file: ParsedFile) -> list[ImportRecord]:
        if parsed_file.language == "python":
            return self._extract_python_imports(parsed_file)
        return self._extract_text_imports(parsed_file)

    def _extract_python_imports(self, parsed_file: ParsedFile) -> list[ImportRecord]:
        try:
            tree = parsed_file.ast or ast.parse(parsed_file.source_text)
        except SyntaxError:
            return self._extract_text_imports(parsed_file)

        records: list[ImportRecord] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    records.append(
                        ImportRecord(
                            file_path=parsed_file.path,
                            source=alias.name,
                            imported_name=alias.name,
                            alias=alias.asname,
                            kind="import",
                        )
                    )
            elif isinstance(node, ast.ImportFrom):
                source = "." * node.level + (node.module or "")
                for alias in node.names:
                    records.append(
                        ImportRecord(
                            file_path=parsed_file.path,
                            source=source,
                            imported_name=alias.name,
                            alias=alias.asname,
                            kind="from_import",
                        )
                    )

        return records

    def _extract_text_imports(self, parsed_file: ParsedFile) -> list[ImportRecord]:
        records: list[ImportRecord] = []
        lines = parsed_file.source_text.splitlines()

        for line in lines:
            stripped = line.strip()

            match = re.match(r"import\s+.*?\s+from\s+[\"'](.+?)[\"']", stripped)
            if match:
                records.append(
                    ImportRecord(
                        file_path=parsed_file.path,
                        source=self._normalize_import_source(match.group(1)),
                        imported_name=None,
                        alias=None,
                        kind="import_from",
                    )
                )
                continue

            match = re.match(r"import\s+[\"'](.+?)[\"']", stripped)
            if match:
                records.append(
                    ImportRecord(
                        file_path=parsed_file.path,
                        source=self._normalize_import_source(match.group(1)),
                        imported_name=None,
                        alias=None,
                        kind="side_effect_import",
                    )
                )

        return records

    def _normalize_import_source(self, source: str) -> str:
        return source.strip()
