"""
Build deterministic summary documents from extracted structure.
"""

from __future__ import annotations

from collections import defaultdict

from ..models import SummaryDocument
from ..utils.hashing import stable_id


class SummaryDocumentBuilder:
    def build(self, file_structures: list[object]) -> list[SummaryDocument]:
        docs: list[SummaryDocument] = []
        docs.extend(
            self._build_file_summary(file_structure)
            for file_structure in file_structures
        )
        docs.extend(self._build_module_summary(file_structures))
        return docs

    def _build_file_summary(self, file_structure) -> SummaryDocument:
        symbols = getattr(file_structure, "symbols", [])
        imports = getattr(file_structure, "imports", [])
        kinds = ", ".join(f"{symbol.kind}:{symbol.name}" for symbol in symbols[:20])
        text = "\n".join(
            [
                f"file: {file_structure.file_path}",
                f"symbol_count: {len(symbols)}",
                f"import_count: {len(imports)}",
                f"symbols: {kinds}",
            ]
        )
        return SummaryDocument(
            id=stable_id("summary", "file", file_structure.file_path),
            file_path=file_structure.file_path,
            scope="file",
            text=text,
        )

    def _build_module_summary(
        self, file_structures: list[object]
    ) -> list[SummaryDocument]:
        grouped: dict[str, list[object]] = defaultdict(list)
        for file_structure in file_structures:
            module = (
                file_structure.file_path.rsplit("/", 1)[0]
                if "/" in file_structure.file_path
                else "."
            )
            grouped[module].append(file_structure)

        docs: list[SummaryDocument] = []
        for module, items in grouped.items():
            file_paths = [item.file_path for item in items]
            symbol_count = sum(len(getattr(item, "symbols", [])) for item in items)
            text = "\n".join(
                [
                    f"module: {module}",
                    f"file_count: {len(items)}",
                    f"symbol_count: {symbol_count}",
                    f"files: {', '.join(file_paths[:20])}",
                ]
            )
            docs.append(
                SummaryDocument(
                    id=stable_id("summary", "module", module),
                    file_path=module,
                    scope="module",
                    text=text,
                )
            )
        return docs
