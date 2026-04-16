"""
Bridge from extraction output to indexing input.
"""

from __future__ import annotations

from ..models import IndexInput


class IndexInputBuilder:
    def build(self, extraction_result) -> IndexInput:
        return IndexInput(files=list(getattr(extraction_result, "files", [])))

    def _build_symbol_inputs(self, extraction_result):
        return []

    def _build_chunk_inputs(self, extraction_result):
        return []

    def _build_summary_inputs(self, extraction_result):
        return []

    def _build_graph_inputs(self, extraction_result):
        return []
