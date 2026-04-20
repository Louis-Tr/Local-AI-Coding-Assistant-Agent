"""Protocols for the retrieval layer."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .models import QueryIntent, RetrievalCandidate, RetrievalQuery, RetrievalResult


@runtime_checkable
class QueryNormalizerProtocol(Protocol):
    def normalize(self, text: str) -> str: ...


@runtime_checkable
class IntentClassifierProtocol(Protocol):
    def classify(self, query: RetrievalQuery) -> QueryIntent: ...


@runtime_checkable
class QueryAnalyzerProtocol(Protocol):
    def analyze(
        self, raw_text: str, top_k: int, filters: dict | None = None
    ) -> RetrievalQuery: ...


@runtime_checkable
class LexicalRetrieverProtocol(Protocol):
    def retrieve(
        self, query: RetrievalQuery, top_k: int
    ) -> list[RetrievalCandidate]: ...


@runtime_checkable
class VectorRetrieverProtocol(Protocol):
    def retrieve(
        self, query: RetrievalQuery, top_k: int
    ) -> list[RetrievalCandidate]: ...


@runtime_checkable
class SummaryRetrieverProtocol(Protocol):
    def retrieve(
        self, query: RetrievalQuery, top_k: int
    ) -> list[RetrievalCandidate]: ...


@runtime_checkable
class MetadataFilterProtocol(Protocol):
    def filter(
        self, candidates: list[RetrievalCandidate], query: RetrievalQuery
    ) -> list[RetrievalCandidate]: ...


@runtime_checkable
class GraphExpanderProtocol(Protocol):
    def expand(
        self, seed_candidates: list[RetrievalCandidate], depth: int
    ) -> list[RetrievalCandidate]: ...


@runtime_checkable
class CandidateMergerProtocol(Protocol):
    def merge(
        self,
        lexical: list[RetrievalCandidate],
        vector: list[RetrievalCandidate],
        summary: list[RetrievalCandidate],
        graph: list[RetrievalCandidate],
    ) -> list[RetrievalCandidate]: ...


@runtime_checkable
class ScoreFusionProtocol(Protocol):
    def fuse(
        self, candidates: list[RetrievalCandidate], config
    ) -> list[RetrievalCandidate]: ...


@runtime_checkable
class RerankerProtocol(Protocol):
    def rerank(
        self, candidates: list[RetrievalCandidate], query: RetrievalQuery, top_k: int
    ) -> list[RetrievalCandidate]: ...


@runtime_checkable
class RetrievalResultBuilderProtocol(Protocol):
    def build(
        self,
        query: RetrievalQuery,
        intent: QueryIntent,
        candidates: list[RetrievalCandidate],
    ) -> RetrievalResult: ...
