def test_optional_full_index_build(simple_repo, tmp_path):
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

    output_dir = tmp_path / "indexes"
    result = indexing_service.build(
        extraction_result=extraction_result,
        output_dir=str(output_dir),
        repo_id="simple_project",
    )

    assert (output_dir / "lexical_index.json").exists()
    assert (output_dir / "vector_index.json").exists()
    assert (output_dir / "graph_store.json").exists()
    assert (output_dir / "summary_index.json").exists()
    assert (output_dir / "metadata_store.json").exists()
    assert (output_dir / "index_manifest.json").exists()

    assert result.stats.lexical_count > 0
    assert result.stats.vector_count > 0
    assert result.stats.summary_count > 0
    assert result.stats.graph_node_count > 0
    assert result.stats.graph_edge_count > 0
