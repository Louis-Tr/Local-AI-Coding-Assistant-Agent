EXPECTED_FILES = {
    "src/app.py",
    "src/api/user_api.py",
    "src/core/base.py",
    "src/services/user_service.py",
    "tests/test_smoke.py",
}


def test_ingestion_exact_files(simple_repo):
    from indexing_engine.ingestion.ignore_manager import IgnoreManager
    from indexing_engine.ingestion.language_detector import LanguageDetector
    from indexing_engine.ingestion.file_hasher import FileHasher
    from indexing_engine.ingestion.repo_scanner import RepoScanner

    scanner = RepoScanner(
        ignore_manager=IgnoreManager(),
        language_detector=LanguageDetector(),
        file_hasher=FileHasher(),
    )
    files = scanner.scan(str(simple_repo))
    paths = {f.path for f in files}

    assert paths == EXPECTED_FILES
    assert all(f.language == "python" for f in files)
    assert all(f.hash for f in files)
