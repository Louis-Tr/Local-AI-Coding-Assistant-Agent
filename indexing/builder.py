from __future__ import annotations

from pathlib import Path

from .controller import IndexSystemController
from .models import IndexingConfig


def build_index_system(repo_path: Path | str, storage_path: Path | str) -> IndexSystemController:
    config = IndexingConfig(
        repo_path=Path(repo_path).resolve(),
        storage_path=Path(storage_path).resolve(),
    )
    return IndexSystemController(config)
