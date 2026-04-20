"""
Structured metadata storage for fast filters and lookups.
"""

from __future__ import annotations

import json
from dataclasses import asdict

from ..models import MetadataRecord


class MetadataStore:
    def __init__(self) -> None:
        self._records: list[MetadataRecord] = []

    def save(self, records: list[MetadataRecord], path: str | None = None) -> None:
        self._records = list(records)
        if path is not None:
            with open(path, "w", encoding="utf-8") as file_obj:
                json.dump(
                    [asdict(record) for record in self._records],
                    file_obj,
                    ensure_ascii=False,
                    indent=2,
                )

    def load(self, path: str) -> None:
        with open(path, "r", encoding="utf-8") as file_obj:
            payload = json.load(file_obj)
        self._records = [MetadataRecord(**item) for item in payload]

    def filter_by_language(self, language: str) -> list[MetadataRecord]:
        language = language.casefold()
        return [
            record for record in self._records if record.language.casefold() == language
        ]

    def filter_by_symbol_kind(self, kind: str) -> list[MetadataRecord]:
        kind = kind.casefold()
        return [
            record
            for record in self._records
            if (record.symbol_kind or "").casefold() == kind
        ]

    def get_by_file_path(self, path: str) -> list[MetadataRecord]:
        return [record for record in self._records if record.file_path == path]

    def get_by_symbol_id(self, symbol_id: str) -> list[MetadataRecord]:
        return [record for record in self._records if record.symbol_id == symbol_id]
