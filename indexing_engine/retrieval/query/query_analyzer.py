"""Build analyzed query objects."""

from __future__ import annotations

import re

from .query_normalizer import QueryNormalizer
from ..models import RetrievalQuery


class QueryAnalyzer:
    def __init__(self, query_normalizer: QueryNormalizer | None = None) -> None:
        self._query_normalizer = query_normalizer or QueryNormalizer()

    def analyze(
        self, raw_text: str, top_k: int, filters: dict | None = None
    ) -> RetrievalQuery:
        normalized_text = self._query_normalizer.normalize(raw_text)
        extracted_filters = self._extract_filters(filters)
        keywords = self._extract_keywords(normalized_text)
        return RetrievalQuery(
            raw_text=raw_text,
            normalized_text=normalized_text,
            filters=extracted_filters,
            keywords=keywords,
            top_k=top_k,
        )

    def _extract_filters(self, filters: dict | None) -> dict:
        return dict(filters or {})

    def _extract_keywords(self, normalized_text: str) -> list[str]:
        words = re.findall(r"[a-zA-Z_][a-zA-Z0-9_./-]*", normalized_text)
        seen: set[str] = set()
        result: list[str] = []
        for word in words:
            if word not in seen:
                seen.add(word)
                result.append(word)
        return result
