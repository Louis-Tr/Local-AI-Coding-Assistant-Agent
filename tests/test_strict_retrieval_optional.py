from __future__ import annotations

from indexing.orchestration.build_coordinator import IndexBuildCoordinator
from indexing.retrieval.models import FileContextResult
from indexing.retrieval.retrieval_engine import RetrievalEngine
from indexing.storage.index_repository import IndexRepository
from indexing.storage.read_view import IndexReadView


def test_optional_retrieval_finds_routes_file(simple_repo, tmp_path):
    db_path = tmp_path / "index.sqlite3"
    repository = IndexRepository(db_path)
    coordinator = IndexBuildCoordinator(repository)
    coordinator.build_full(simple_repo)

    engine = RetrievalEngine(IndexReadView(db_path))
    result = engine.get_context_for_query("file api/routes.py", scope="file")

    assert isinstance(result, FileContextResult)
    assert (result.file.file_path or "").endswith("api/routes.py")
