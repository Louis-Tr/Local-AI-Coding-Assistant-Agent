"""
Simple local vector similarity index.
"""

from __future__ import annotations

import json
from dataclasses import asdict

from ..models import VectorDocument
from ..utils.hashing import cosine_similarity


class VectorIndex:
    def __init__(self) -> None:
        self._documents: dict[str, VectorDocument] = {}

    def index(self, documents: list[VectorDocument]) -> None:
        self._documents = {doc.id: doc for doc in documents}

    def save(self, path: str) -> None:
        payload = {"documents": [asdict(doc) for doc in self._documents.values()]}
        with open(path, "w", encoding="utf-8") as file_obj:
            json.dump(payload, file_obj, ensure_ascii=False, indent=2)

    def load(self, path: str) -> None:
        with open(path, "r", encoding="utf-8") as file_obj:
            payload = json.load(file_obj)
        documents = [VectorDocument(**item) for item in payload.get("documents", [])]
        self.index(documents)

    def search(
        self, query_embedding: list[float], limit: int = 10
    ) -> list[tuple[str, float]]:
        scored: list[tuple[str, float]] = []
        for doc in self._documents.values():
            score = cosine_similarity(query_embedding, doc.embedding or [])
            scored.append((doc.id, score))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:limit]

    def get_document(self, doc_id: str):
        return self._documents.get(doc_id)
