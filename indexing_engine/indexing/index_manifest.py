"""
Index manifest for describing a built index set.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from .models import IndexStats


@dataclass(slots=True, frozen=True)
class IndexManifest:
    repo_id: str
    built_at: str
    schema_version: str
    extractor_version: str
    embedding_model_name: str
    stats: IndexStats
    storage_paths: dict[str, str]

    @classmethod
    def build(
        cls,
        repo_id: str,
        stats: IndexStats,
        storage_paths: dict[str, str],
        embedding_model_name: str = "",
        schema_version: str = "v1",
        extractor_version: str = "v1",
    ) -> "IndexManifest":
        return cls(
            repo_id=repo_id,
            built_at=datetime.now(timezone.utc).isoformat(),
            schema_version=schema_version,
            extractor_version=extractor_version,
            embedding_model_name=embedding_model_name,
            stats=stats,
            storage_paths=storage_paths,
        )

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as file_obj:
            json.dump(asdict(self), file_obj, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: str) -> "IndexManifest":
        with open(path, "r", encoding="utf-8") as file_obj:
            payload = json.load(file_obj)
        payload["stats"] = IndexStats(**payload["stats"])
        return cls(**payload)
