EXPECTED_SYMBOLS = {
    "src/core/base.py": {
        ("BaseProcessor", "class"),
        ("normalize", "method"),
    },
    "src/services/user_service.py": {
        ("UserService", "class"),
        ("get_user_name", "method"),
        ("format_user", "method"),
    },
    "src/api/user_api.py": {
        ("get_user_payload", "function"),
    },
    "src/app.py": {
        ("main", "function"),
    },
    "tests/test_smoke.py": {
        ("test_main", "function"),
    },
}

EXPECTED_IMPORT_SUBSTRINGS = {
    "src/services/user_service.py": {"src.core.base"},
    "src/api/user_api.py": {"src.services.user_service"},
    "src/app.py": {"src.api.user_api"},
}

EXPECTED_INHERITANCE = {
    ("src/services/user_service.py", "extends", "BaseProcessor"),
}

EXPECTED_CALL_SUBSTRINGS = {
    ("src/services/user_service.py", "self.normalize"),
    ("src/services/user_service.py", "self.get_user_name"),
    ("src/api/user_api.py", "UserService"),
    ("src/api/user_api.py", "service.format_user"),
    ("src/app.py", "get_user_payload"),
}


def _build_extraction(simple_repo):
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

    scanner = RepoScanner(IgnoreManager(), LanguageDetector(), FileHasher())
    files = scanner.scan(str(simple_repo))

    fallback = FallbackTextParser()
    registry = LanguageRegistry(default_parser=fallback)
    for language in [
        "python",
        "javascript",
        "typescript",
        "json",
        "markdown",
        "yaml",
        "java",
        "sql",
    ]:
        registry.register(language, fallback)

    service = ExtractionService(
        language_registry=registry,
        symbol_extractor=SymbolExtractor(),
        import_extractor=ImportExtractor(),
        call_extractor=CallExtractor(),
        inheritance_extractor=InheritanceExtractor(),
        doc_extractor=DocExtractor(),
        chunk_builder=ChunkBuilder(),
    )
    return service.run(files)


def test_extraction_exact_symbols(simple_repo):
    result = _build_extraction(simple_repo)
    actual = {}
    for fs in result.files:
        actual[fs.file_path] = {(s.name, s.kind) for s in fs.symbols}
    assert actual == EXPECTED_SYMBOLS


def test_extraction_expected_imports(simple_repo):
    result = _build_extraction(simple_repo)
    imports_by_file = {}
    for fs in result.files:
        imports_by_file[fs.file_path] = {imp.source for imp in fs.imports}

    for file_path, expected_sources in EXPECTED_IMPORT_SUBSTRINGS.items():
        for expected in expected_sources:
            assert any(expected in source for source in imports_by_file[file_path]), (
                file_path,
                imports_by_file[file_path],
            )


def test_extraction_expected_inheritance(simple_repo):
    result = _build_extraction(simple_repo)

    actual = set()
    symbol_lookup = {}
    for fs in result.files:
        for s in fs.symbols:
            symbol_lookup[s.id] = (fs.file_path, s.name, s.kind)

    for fs in result.files:
        for rel in fs.inheritances:
            file_path, symbol_name, _ = symbol_lookup[rel.symbol_id]
            actual.add((file_path, rel.relation_type, rel.base_name))

    assert EXPECTED_INHERITANCE.issubset(actual)


def test_extraction_expected_calls(simple_repo):
    result = _build_extraction(simple_repo)
    actual = {
        (fs.file_path, call.callee_name) for fs in result.files for call in fs.calls
    }

    for expected in EXPECTED_CALL_SUBSTRINGS:
        assert expected in actual, (expected, actual)


def test_extraction_builds_chunks(simple_repo):
    result = _build_extraction(simple_repo)
    assert all(len(fs.chunks) >= 1 for fs in result.files)
    assert any(
        chunk.chunk_type == "symbol" for fs in result.files for chunk in fs.chunks
    )
