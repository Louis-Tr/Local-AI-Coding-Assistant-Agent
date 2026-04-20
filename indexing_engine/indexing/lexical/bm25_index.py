"""
Lightweight BM25-style lexical index.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import asdict

from ..models import LexicalDocument
from ..utils.tokenization import tokenize


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._b = b
        self._documents: dict[str, LexicalDocument] = {}
        self._doc_len: dict[str, int] = {}
        self._term_freqs: dict[str, Counter[str]] = {}
        self._postings: dict[str, dict[str, int]] = defaultdict(dict)
        self._avg_doc_len: float = 0.0

    def index(self, documents: list[LexicalDocument]) -> None:
        self._documents = {doc.id: doc for doc in documents}
        self._doc_len = {}
        self._term_freqs = {}
        self._postings = defaultdict(dict)

        total_len = 0
        for doc in documents:
            tf = Counter(doc.tokens)
            self._term_freqs[doc.id] = tf
            doc_len = len(doc.tokens)
            self._doc_len[doc.id] = doc_len
            total_len += doc_len
            for term, freq in tf.items():
                self._postings[term][doc.id] = freq

        self._avg_doc_len = (total_len / len(documents)) if documents else 0.0

    def save(self, path: str) -> None:
        payload = {
            "documents": [asdict(doc) for doc in self._documents.values()],
            "k1": self._k1,
            "b": self._b,
        }
        with open(path, "w", encoding="utf-8") as file_obj:
            json.dump(payload, file_obj, ensure_ascii=False, indent=2)

    def load(self, path: str) -> None:
        with open(path, "r", encoding="utf-8") as file_obj:
            payload = json.load(file_obj)
        self._k1 = payload.get("k1", 1.5)
        self._b = payload.get("b", 0.75)
        docs = [LexicalDocument(**item) for item in payload.get("documents", [])]
        self.index(docs)

    def search(self, query: str, limit: int = 10) -> list[tuple[str, float]]:
        query_terms = tokenize(query)
        num_docs = len(self._documents)
        if not query_terms or num_docs == 0:
            return []

        scores: dict[str, float] = defaultdict(float)

        for term in query_terms:
            postings = self._postings.get(term, {})
            df = len(postings)
            if df == 0:
                continue
            idf = math.log(1 + (num_docs - df + 0.5) / (df + 0.5))
            for doc_id, freq in postings.items():
                doc_len = self._doc_len[doc_id]
                denom = freq + self._k1 * (
                    1 - self._b + self._b * (doc_len / (self._avg_doc_len or 1.0))
                )
                score = idf * ((freq * (self._k1 + 1)) / denom)
                scores[doc_id] += score

        return sorted(scores.items(), key=lambda item: item[1], reverse=True)[:limit]

    def get_document(self, doc_id: str) -> LexicalDocument | None:
        return self._documents.get(doc_id)
