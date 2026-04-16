"""
Simple lexical summary index.
"""

from __future__ import annotations

import json
from dataclasses import asdict

from ..models import SummaryDocument
from ..utils.tokenization import tokenize


class SummaryIndex:
    def __init__(self) -> None:
        self._documents: dict[str, SummaryDocument] = {}
        self._doc_tokens: dict[str, set[str]] = {}

    def index(self, documents: list[SummaryDocument]) -> None:
        self._documents = {doc.id: doc for doc in documents}
        self._doc_tokens = {doc.id: set(tokenize(doc.text)) for doc in documents}

    def save(self, path: str) -> None:
        payload = {"documents": [asdict(doc) for doc in self._documents.values()]}
        with open(path, "w", encoding="utf-8") as file_obj:
            json.dump(payload, file_obj, ensure_ascii=False, indent=2)

    def load(self, path: str) -> None:
        with open(path, "r", encoding="utf-8") as file_obj:
            payload = json.load(file_obj)
        docs = [SummaryDocument(**item) for item in payload.get("documents", [])]
        self.index(docs)

    def search(self, query: str, limit: int = 10) -> list[tuple[str, float]]:
        query_tokens = set(tokenize(query))
        scores: list[tuple[str, float]] = []
        for doc_id, tokens in self._doc_tokens.items():
            if not tokens:
                continue
            overlap = len(query_tokens & tokens)
            union = len(query_tokens | tokens) or 1
            score = overlap / union
            scores.append((doc_id, score))
        scores.sort(key=lambda item: item[1], reverse=True)
        return scores[:limit]

    def get_document(self, doc_id: str):
        return self._documents.get(doc_id)
