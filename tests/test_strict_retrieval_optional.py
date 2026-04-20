def test_optional_retrieval_finds_main(simple_repo, tmp_path):
    from indexing_engine.ingestion.ignore_manager import IgnoreManager
    from indexing_engine.ingestion.language_detector import LanguageDetector
    from indexing_engine.ingestion.file_hasher import FileHasher
    from indexing_engine.ingestion.repo_scanner import RepoScanner

    from indexing_engine.extraction.language_registry import LanguageRegistry
    from indexing_engine.extraction.parsers.fallback_text_parser import (
        FallbackTextParser,
    )
    from indexing_engine.extraction.extractors.symbol_extractor import SymbolExtractor
    from indexing_engine.extraction.extractors.import_extractor import ImportExtractor
    from indexing_engine.extraction.extractors.call_extractor import CallExtractor
    from indexing_engine.extraction.extractors.inheritance_extractor import (
        InheritanceExtractor,
    )
    from indexing_engine.extraction.extractors.doc_extractor import DocExtractor
    from indexing_engine.extraction.extractors.chunk_builder import ChunkBuilder
    from indexing_engine.extraction.extraction_service import ExtractionService

    from indexing_engine.indexing.builders.index_input_builder import IndexInputBuilder
    from indexing_engine.indexing.lexical.lexical_document_builder import (
        LexicalDocumentBuilder,
    )
    from indexing_engine.indexing.lexical.bm25_index import BM25Index
    from indexing_engine.indexing.vector.vector_document_builder import (
        VectorDocumentBuilder,
    )
    from indexing_engine.indexing.vector.embedding_provider import EmbeddingProvider
    from indexing_engine.indexing.vector.vector_index import VectorIndex
    from indexing_engine.indexing.graph.graph_builder import GraphBuilder
    from indexing_engine.indexing.graph.graph_store import GraphStore
    from indexing_engine.indexing.summary.summary_document_builder import (
        SummaryDocumentBuilder,
    )
    from indexing_engine.indexing.summary.summary_index import SummaryIndex
    from indexing_engine.indexing.metadata.metadata_store import MetadataStore
    from indexing_engine.indexing.indexing_service import IndexingService

    from indexing_engine.retrieval.retrieval_config import RetrievalConfig
    from indexing_engine.retrieval.query.query_normalizer import QueryNormalizer
    from indexing_engine.retrieval.query.intent_classifier import IntentClassifier
    from indexing_engine.retrieval.query.query_analyzer import QueryAnalyzer
    from indexing_engine.retrieval.lexical.lexical_retriever import LexicalRetriever
    from indexing_engine.retrieval.vector.vector_retriever import VectorRetriever
    from indexing_engine.retrieval.summary.summary_retriever import SummaryRetriever
    from indexing_engine.retrieval.filters.metadata_filter import MetadataFilter
    from indexing_engine.retrieval.graph.graph_expander import GraphExpander
    from indexing_engine.retrieval.ranking.candidate_merger import CandidateMerger
    from indexing_engine.retrieval.ranking.score_fusion import ScoreFusion
    from indexing_engine.retrieval.ranking.reranker import Reranker
    from indexing_engine.retrieval.builders.retrieval_result_builder import (
        RetrievalResultBuilder,
    )
    from indexing_engine.retrieval.retrieval_service import RetrievalService

    scanner = RepoScanner(IgnoreManager(), LanguageDetector(), FileHasher())
    files = scanner.scan(str(simple_repo))

    fallback = FallbackTextParser()
    registry = LanguageRegistry(default_parser=fallback)
    registry.register("python", fallback)

    extraction_service = ExtractionService(
        language_registry=registry,
        symbol_extractor=SymbolExtractor(),
        import_extractor=ImportExtractor(),
        call_extractor=CallExtractor(),
        inheritance_extractor=InheritanceExtractor(),
        doc_extractor=DocExtractor(),
        chunk_builder=ChunkBuilder(),
    )
    extraction_result = extraction_service.run(files)

    output_dir = tmp_path / "indexes"
    indexing_service = IndexingService(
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
    indexing_service.build(
        extraction_result=extraction_result,
        output_dir=str(output_dir),
        repo_id="simple_project",
    )

    lexical_index = BM25Index()
    lexical_index.load(str(output_dir / "lexical_index.json"))

    vector_index = VectorIndex()
    vector_index.load(str(output_dir / "vector_index.json"))

    summary_index = SummaryIndex()
    summary_index.load(str(output_dir / "summary_index.json"))

    graph_store = GraphStore()
    graph_store.load(str(output_dir / "graph_store.json"))

    metadata_store = MetadataStore()
    metadata_store.load(str(output_dir / "metadata_store.json"))

    retrieval_service = RetrievalService(
        config=RetrievalConfig(),
        query_analyzer=QueryAnalyzer(query_normalizer=QueryNormalizer()),
        intent_classifier=IntentClassifier(),
        lexical_retriever=LexicalRetriever(lexical_index=lexical_index),
        vector_retriever=VectorRetriever(
            vector_index=vector_index, embedding_provider=EmbeddingProvider()
        ),
        summary_retriever=SummaryRetriever(summary_index=summary_index),
        metadata_filter=MetadataFilter(),
        graph_expander=GraphExpander(graph_store=graph_store),
        candidate_merger=CandidateMerger(),
        score_fusion=ScoreFusion(),
        reranker=Reranker(),
        result_builder=RetrievalResultBuilder(),
    )

    result = retrieval_service.retrieve("find main function", top_k=5)
    assert len(result.candidates) >= 1

    top_paths = [c.file_path for c in result.candidates[:3]]
    assert "src/app.py" in top_paths
