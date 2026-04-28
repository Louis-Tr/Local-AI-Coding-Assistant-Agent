from __future__ import annotations

from indexing.scanner.models import FileStatus
from indexing.scanner.repository_scanner import RepositoryScanner


def test_ingestion_exact_files(simple_repo):
    scan = RepositoryScanner().scan(simple_repo)
    paths = {f.path for f in scan.files}

    assert paths == {"api/routes.py", "main.py"}
    assert all(f.language == "python" for f in scan.files)
    assert all(f.status in {FileStatus.NEW, FileStatus.UNCHANGED} for f in scan.files)
