from __future__ import annotations

import logging

from indexing_engine.context_assembly.assembly_service import AssemblyService
from indexing_engine.engine.config import EngineConfig
from indexing_engine.extraction.extraction_service import ExtractionService
from indexing_engine.extraction.extractors.call_extractor import CallExtractor
from indexing_engine.extraction.extractors.chunk_builder import ChunkBuilder
from indexing_engine.extraction.extractors.doc_extractor import DocExtractor
from indexing_engine.extraction.extractors.import_extractor import ImportExtractor
from indexing_engine.extraction.extractors.inheritance_extractor import (
    InheritanceExtractor,
)
from indexing_engine.extraction.extractors.symbol_extractor import SymbolExtractor
from indexing_engine.extraction.language_registry import LanguageRegistry
from indexing_engine.extraction.parsers.fallback_text_parser import FallbackTextParser
from indexing_engine.indexing.builders.index_input_builder import IndexInputBuilder
from indexing_engine.indexing.graph.graph_builder import GraphBuilder
from indexing_engine.indexing.graph.graph_store import GraphStore
from indexing_engine.indexing.indexing_service import IndexingService
from indexing_engine.indexing.lexical.bm25_index import BM25Index
from indexing_engine.indexing.lexical.lexical_document_builder import (
    LexicalDocumentBuilder,
)
from indexing_engine.indexing.metadata.metadata_store import MetadataStore
from indexing_engine.indexing.summary.summary_document_builder import (
    SummaryDocumentBuilder,
)
from indexing_engine.indexing.summary.summary_index import SummaryIndex
from indexing_engine.indexing.vector.embedding_provider import EmbeddingProvider
from indexing_engine.indexing.vector.vector_document_builder import (
    VectorDocumentBuilder,
)
from indexing_engine.indexing.vector.vector_index import VectorIndex
from indexing_engine.ingestion.change_detector import ChangeDetector
from indexing_engine.ingestion.file_hasher import FileHasher
from indexing_engine.ingestion.ignore_manager import IgnoreManager
from indexing_engine.ingestion.ingestion_service import IngestionService
from indexing_engine.ingestion.language_detector import LanguageDetector
from indexing_engine.ingestion.repo_scanner import RepoScanner
from indexing_engine.ingestion.snapshot_store import JsonSnapshotStore
from indexing_engine.retrieval.builders.retrieval_result_builder import (
    RetrievalResultBuilder,
)
from indexing_engine.retrieval.filters.metadata_filter import MetadataFilter
from indexing_engine.retrieval.graph.graph_expander import GraphExpander
from indexing_engine.retrieval.lexical.lexical_retriever import LexicalRetriever
from indexing_engine.retrieval.query.intent_classifier import IntentClassifier
from indexing_engine.retrieval.query.query_analyzer import QueryAnalyzer
from indexing_engine.retrieval.query.query_normalizer import QueryNormalizer
from indexing_engine.retrieval.ranking.candidate_merger import CandidateMerger
from indexing_engine.retrieval.ranking.reranker import Reranker
from indexing_engine.retrieval.ranking.score_fusion import ScoreFusion
from indexing_engine.retrieval.retrieval_config import RetrievalConfig
from indexing_engine.retrieval.retrieval_service import RetrievalService
from indexing_engine.retrieval.summary.summary_retriever import SummaryRetriever
from indexing_engine.retrieval.vector.vector_retriever import VectorRetriever

logger = logging.getLogger(__name__)


class IndexEngine:
    def __init__(self, config: EngineConfig) -> None:
        self._config = config

        logger.info("Initializing IndexEngine for repo_root=%s", config.repo_root_path)
        self._ingestion_service = self._build_ingestion_service()
        self._extraction_service = self._build_extraction_service()
        self._indexing_service = self._build_indexing_service()
        self._assembly_service = AssemblyService()

    @classmethod
    def from_config_dict(cls, payload: EngineConfig) -> "IndexEngine":
        config = payload
        return cls(config)

    @property
    def config(self) -> EngineConfig:
        return self._config

    def ingest(self):
        logger.info("Running ingestion for repo=%s", self._config.repo_root_path)
        return self._ingestion_service.run(
            str(self._config.repo_root_path), str(self._config.repo_root_path)
        )

    def extract(self, ingestion_result):
        logger.info("Running extraction for %s files", len(ingestion_result.files))
        return self._extraction_service.run(ingestion_result.files)

    def index(self, extraction_result):
        logger.info(
            "Building indexes in output_dir=%s for repo_id=%s",
            self._config.index_dir_path,
            self._config.repo_root_path.name,
        )
        return self._indexing_service.build(
            extraction_result=extraction_result,
            output_dir=str(self._config.index_dir_path),
            repo_id=self._config.repo_root_path.name,
        )

    def build_indexes(self):
        logger.info("Starting full indexing pipeline")
        ingestion_result = self.ingest()
        extraction_result = self.extract(ingestion_result)
        index_result = self.index(extraction_result)
        logger.info("Completed full indexing pipeline")
        return {
            "ingestion": ingestion_result,
            "extraction": extraction_result,
            "indexing": index_result,
        }

    def create_retrieval_service(self) -> RetrievalService:
        logger.info("Loading persisted indexes from %s", self._config.index_dir_path)
        lexical_index = BM25Index()
        lexical_index.load(str(self._config.index_dir_path / "lexical_index.json"))

        vector_index = VectorIndex()
        vector_index.load(str(self._config.index_dir_path / "vector_index.json"))

        summary_index = SummaryIndex()
        summary_index.load(str(self._config.index_dir_path / "summary_index.json"))

        graph_store = GraphStore()
        graph_store.load(str(self._config.index_dir_path / "graph_store.json"))

        metadata_store = MetadataStore()
        metadata_store.load(str(self._config.index_dir_path / "metadata_store.json"))

        return RetrievalService(
            config=RetrievalConfig(),
            query_analyzer=QueryAnalyzer(query_normalizer=QueryNormalizer()),
            intent_classifier=IntentClassifier(),
            lexical_retriever=LexicalRetriever(lexical_index=lexical_index),
            vector_retriever=VectorRetriever(
                vector_index=vector_index,
                embedding_provider=EmbeddingProvider(),
            ),
            summary_retriever=SummaryRetriever(summary_index=summary_index),
            metadata_filter=MetadataFilter(),
            graph_expander=GraphExpander(graph_store=graph_store),
            candidate_merger=CandidateMerger(),
            score_fusion=ScoreFusion(),
            reranker=Reranker(),
            result_builder=RetrievalResultBuilder(),
        )

    def retrieve(self, query: str):
        logger.info("Retrieving context for query=%r", query)
        retrieval_service = self.create_retrieval_service()
        top_k = self._config.retrieval.get("top_k", 5)
        return retrieval_service.retrieve(query, top_k=top_k)

    def assemble(self, query: str):
        logger.info("Assembling context for query=%r", query)
        retrieval_result = self.retrieve(query)
        intent_name = getattr(retrieval_result.intent, "name", "implementation")
        return self._assembly_service.assemble(
            retrieval_result=retrieval_result,
            raw_query=query,
            intent=intent_name,
        )

    def run(self, query: str):
        logger.info("Running full index + retrieve + assemble flow for query=%r", query)
        self.build_indexes()
        retrieval_result = self.retrieve(query)
        assembly_result = self.assemble(query)
        return {
            "retrieval": retrieval_result,
            "assembly": assembly_result,
        }

    def _build_ingestion_service(self) -> IngestionService:
        return IngestionService(
            repo_scanner=RepoScanner(
                ignore_manager=IgnoreManager(),
                language_detector=LanguageDetector(),
                file_hasher=FileHasher(),
            ),
            snapshot_store=JsonSnapshotStore(
                storage_dir=str(self._config.snapshot_dir_path)
            ),
            change_detector=ChangeDetector(),
        )

    def _build_extraction_service(self) -> ExtractionService:
        fallback_parser = FallbackTextParser()
        registry = LanguageRegistry(default_parser=fallback_parser)

        for language in self._config.supported_languages:
            registry.register(language, fallback_parser)

        return ExtractionService(
            language_registry=registry,
            symbol_extractor=SymbolExtractor(),
            import_extractor=ImportExtractor(),
            call_extractor=CallExtractor(),
            inheritance_extractor=InheritanceExtractor(),
            doc_extractor=DocExtractor(),
            chunk_builder=ChunkBuilder(),
        )

    def _build_indexing_service(self) -> IndexingService:
        return IndexingService(
            lexical_doc_builder=LexicalDocumentBuilder(),
            lexical_index=BM25Index(),
            vector_doc_builder=VectorDocumentBuilder(),
            embedding_provider=EmbeddingProvider(),
            vector_index=VectorIndex(),
            graph_builder=GraphBuilder(),
            graph_store=GraphStore(),
            summary_doc_builder=SummaryDocumentBuilder(),
            summary_index=SummaryIndex(),
            metadata_store=MetadataStore(),
            index_input_builder=IndexInputBuilder(),
        )

    def assemble_from_candidates(self, retrieval_result, selected_candidates):
        logger.info(
            "Assembling context from selected candidates for query=%r",
            getattr(getattr(retrieval_result, "query", None), "raw_text", None),
        )
        raw_query = getattr(getattr(retrieval_result, "query", None), "raw_text", "")
        intent_name = getattr(
            getattr(retrieval_result, "intent", None), "name", "implementation"
        )

        return self._assembly_service.assemble_from_candidates(
            retrieval_result=retrieval_result,
            selected_candidates=selected_candidates,
            raw_query=raw_query,
            intent=intent_name,
        )
