from __future__ import annotations

from indexing.orchestration.build_coordinator import IndexBuildCoordinator
from indexing.storage.index_repository import IndexRepository


def test_optional_full_index_build(simple_repo, tmp_path):
    db_path = tmp_path / "index.sqlite3"
    repository = IndexRepository(db_path)
    coordinator = IndexBuildCoordinator(repository)

    report = coordinator.build_full(simple_repo)

    assert report.run_type == "full"
    assert report.scanned_files >= 2
    assert report.extracted_files >= 2
    assert report.objects >= 1
