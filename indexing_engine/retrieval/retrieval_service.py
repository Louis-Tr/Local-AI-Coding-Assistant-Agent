"""Public orchestration service for retrieval."""

from __future__ import annotations

from .builders.retrieval_result_builder import RetrievalResultBuilder
from .filters.metadata_filter import MetadataFilter
from .query.intent_classifier import IntentClassifier
from .query.query_analyzer import QueryAnalyzer
from .ranking.candidate_merger import CandidateMerger
from .ranking.reranker import Reranker
from .ranking.score_fusion import ScoreFusion
from .retrieval_config import RetrievalConfig


class RetrievalService:
    def __init__(
        self,
        lexical_retriever,
        vector_retriever,
        summary_retriever,
        graph_expander,
        query_analyzer: QueryAnalyzer | None = None,
        intent_classifier: IntentClassifier | None = None,
        metadata_filter: MetadataFilter | None = None,
        candidate_merger: CandidateMerger | None = None,
        score_fusion: ScoreFusion | None = None,
        reranker: Reranker | None = None,
        result_builder: RetrievalResultBuilder | None = None,
        config: RetrievalConfig | None = None,
    ) -> None:
        self._lexical_retriever = lexical_retriever
        self._vector_retriever = vector_retriever
        self._summary_retriever = summary_retriever
        self._graph_expander = graph_expander
        self._query_analyzer = query_analyzer or QueryAnalyzer()
        self._intent_classifier = intent_classifier or IntentClassifier()
        self._metadata_filter = metadata_filter or MetadataFilter()
        self._candidate_merger = candidate_merger or CandidateMerger()
        self._score_fusion = score_fusion or ScoreFusion()
        self._reranker = reranker or Reranker()
        self._result_builder = result_builder or RetrievalResultBuilder()
        self._config = config or RetrievalConfig()

    def retrieve(self, raw_query: str, top_k: int = 20, filters: dict | None = None):
        query = self._query_analyzer.analyze(raw_query, top_k=top_k, filters=filters)
        intent = self._intent_classifier.classify(query)

        lexical_hits = self._retrieve_lexical(query)
        vector_hits = self._retrieve_vector(query)
        summary_hits = self._retrieve_summary(query)

        filtered_lexical = self._metadata_filter.filter(lexical_hits, query)
        filtered_vector = self._metadata_filter.filter(vector_hits, query)
        filtered_summary = self._metadata_filter.filter(summary_hits, query)

        merged_seeds = self._candidate_merger.merge(
            filtered_lexical,
            filtered_vector,
            filtered_summary,
            [],
        )

        graph_hits = self._expand_graph(merged_seeds)

        merged = self._candidate_merger.merge(
            filtered_lexical,
            filtered_vector,
            filtered_summary,
            graph_hits,
        )
        fused = self._score_fusion.fuse(merged, self._config)
        ranked = self._reranker.rerank(fused, query, top_k=query.top_k)
        return self._result_builder.build(query, intent, ranked)

    def _retrieve_lexical(self, query):
        return self._lexical_retriever.retrieve(query, self._config.lexical_top_k)

    def _retrieve_vector(self, query):
        return self._vector_retriever.retrieve(query, self._config.vector_top_k)

    def _retrieve_summary(self, query):
        return self._summary_retriever.retrieve(query, self._config.summary_top_k)

    def _expand_graph(self, merged_seeds):
        return self._graph_expander.expand(merged_seeds, self._config.graph_depth)
