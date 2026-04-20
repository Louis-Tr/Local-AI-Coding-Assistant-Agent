from __future__ import annotations

from pathlib import Path

import pytest

from indexing_engine.extraction.parsers.fallback_text_parser import FallbackTextParser
from indexing_engine.ingestion.file_hasher import FileHasher
from indexing_engine.ingestion.ignore_manager import IgnoreManager
from indexing_engine.ingestion.models import FileRecord, RepoSnapshot
from indexing_engine.ingestion.snapshot_store import JsonSnapshotStore
from indexing_engine.indexing.indexing_service import IndexingService
from indexing_engine.indexing.models import VectorDocument


def test_repo_scanner_hashes_each_file_once(tmp_path: Path):
    from indexing_engine.ingestion.language_detector import LanguageDetector
    from indexing_engine.ingestion.repo_scanner import RepoScanner

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    source_path = repo_root / "a.py"
    source_path.write_text("print('hi')\n", encoding="utf-8")

    class CountingFileHasher(FileHasher):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def hash_file(self, path: Path) -> str:
            self.calls += 1
            return super().hash_file(path)

    hasher = CountingFileHasher()
    scanner = RepoScanner(IgnoreManager(), LanguageDetector(), hasher)

    files = scanner.scan(str(repo_root))

    assert len(files) == 1
    assert hasher.calls == 1


def test_snapshot_store_load_deserializes_file_records(tmp_path: Path):
    snapshot_dir = tmp_path / "snapshots"
    store = JsonSnapshotStore(storage_dir=str(snapshot_dir))

    file_record = FileRecord(
        path="src/app.py",
        absolute_path="/tmp/repo/src/app.py",
        extension=".py",
        language="python",
        size=10,
        hash="abc123",
        last_modified_ms=1000,
    )
    snapshot = RepoSnapshot(
        repo_root="/tmp/repo",
        scanned_at="2026-01-01T00:00:00+00:00",
        files=[file_record],
    )

    store.save(snapshot, repo_id="repo-1")
    loaded = store.load("/tmp/repo", repo_id="repo-1")

    assert loaded is not None
    assert loaded.files
    assert isinstance(loaded.files[0], FileRecord)
    assert loaded.files[0].path == "src/app.py"


def test_fallback_text_parser_parses_python_ast(tmp_path: Path):
    source_path = tmp_path / "main.py"
    source_path.write_text("def run(x):\n    return x\n", encoding="utf-8")

    file_record = FileRecord(
        path="main.py",
        absolute_path=str(source_path),
        extension=".py",
        language="python",
        size=source_path.stat().st_size,
        hash="h",
        last_modified_ms=1,
    )
    parser = FallbackTextParser()

    parsed = parser.parse(file_record)

    assert parsed.ast is not None
    assert parsed.parse_errors == []


def test_indexing_service_rejects_mismatched_embeddings(tmp_path: Path):
    class DummyIndexInputBuilder:
        def build(self, extraction_result):
            return extraction_result

    class DummyVectorDocBuilder:
        def build(self, file_structures):
            return [
                VectorDocument(
                    id="d1",
                    file_path="a.py",
                    symbol_id=None,
                    text="first",
                    embedding=None,
                    metadata={},
                ),
                VectorDocument(
                    id="d2",
                    file_path="a.py",
                    symbol_id=None,
                    text="second",
                    embedding=None,
                    metadata={},
                ),
            ]

    class DummyEmbeddingProvider:
        def embed(self, texts):
            return [[0.1, 0.2]]  # intentionally wrong length

        def model_name(self):
            return "dummy"

    class DummyLexicalBuilder:
        def build(self, file_structures):
            return []

    class DummySummaryBuilder:
        def build(self, file_structures):
            return []

    class DummyGraphBuilder:
        def build(self, file_structures):
            return [], []

    class DummyStore:
        def index(self, docs):
            return None

        def save(self, *args, **kwargs):
            return None

    service = IndexingService(
        lexical_doc_builder=DummyLexicalBuilder(),
        lexical_index=DummyStore(),
        vector_doc_builder=DummyVectorDocBuilder(),
        embedding_provider=DummyEmbeddingProvider(),
        vector_index=DummyStore(),
        graph_builder=DummyGraphBuilder(),
        graph_store=DummyStore(),
        summary_doc_builder=DummySummaryBuilder(),
        summary_index=DummyStore(),
        metadata_store=DummyStore(),
        index_input_builder=DummyIndexInputBuilder(),
    )

    extraction_result = type("DummyExtractionResult", (), {"files": []})()
    with pytest.raises(ValueError, match="mismatched embedding count"):
        service.build(extraction_result, output_dir=str(tmp_path))
