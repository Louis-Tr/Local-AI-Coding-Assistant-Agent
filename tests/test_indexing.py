from pathlib import Path
import pytest


from indexing.orchestration.build_coordinator import IndexBuildCoordinator, IndexingConfig

@pytest.fixture
def load_config() -> Config:
    return IndexingConfig(
        repo_root=Path("/path/to/repo"),
        index_store_dir=Path("/path/to/index"),
    )

@pytest.fixture
def indexing_config(tmp_path: Path) -> IndexingConfig:
    repo_root = tmp_path / "simple_project"
    repo_root.mkdir()

    (repo_root / "main.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        encoding="utf-8",
    )

    return IndexingConfig(
        repo_root=repo_root,
        index_store_dir=tmp_path / ".index",
    )

def test_indexing(indexing_config: IndexingConfig) -> None:
    coordinator = IndexBuildCoordinator(config=indexing_config)
    report = coordinator.build()
    assert report.run_type == "full"
    assert report.extracted_files > 0

    # Rebuild should be incremental and extract fewer files.
    report2 = coordinator.build()
    assert report2.run_type == "incremental"
    assert report2.extracted_files <= report.extracted_files
