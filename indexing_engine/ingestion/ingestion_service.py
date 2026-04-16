"""
Ingestion service for the ingestion layer.

This module is the public orchestration entrypoint for repository ingestion.

Responsibilities:
- load previous snapshot
- scan current repository files
- detect changes
- persist new snapshot
- return final ingestion result

Non-responsibilities:
- path filtering details
- language detection details
- hashing details
- AST parsing
"""

from __future__ import annotations

from datetime import datetime, timezone

from .interfaces import (
    ChangeDetectorProtocol,
    RepoScannerProtocol,
    SnapshotStoreProtocol,
)
from .models import IngestionResult, RepoSnapshot


class IngestionService:
    """
    Public orchestration service for ingestion V1.

    This is the single entrypoint upper layers should call to ingest a
    repository and obtain normalized file records plus change information.
    """

    def __init__(
        self,
        repo_scanner: RepoScannerProtocol,
        snapshot_store: SnapshotStoreProtocol,
        change_detector: ChangeDetectorProtocol,
    ) -> None:
        """
        Initialize the ingestion service.

        Args:
            repo_scanner:
                Component that scans the repository and returns FileRecord items.

            snapshot_store:
                Component that loads and saves repository snapshots.

            change_detector:
                Component that compares previous and current file states.
        """
        self._repo_scanner = repo_scanner
        self._snapshot_store = snapshot_store
        self._change_detector = change_detector

    def run(self, repo_root: str) -> IngestionResult:
        """
        Run the full ingestion pipeline for the given repository.

        Pipeline:
        1. load previous snapshot
        2. scan current repository files
        3. detect changes
        4. save new snapshot
        5. return final ingestion result

        Args:
            repo_root:
                Root path of the repository to ingest.

        Returns:
            Final IngestionResult for the current repository state.
        """
        previous_snapshot = self._snapshot_store.load(repo_root)
        current_files = self._repo_scanner.scan(repo_root)
        changes = self._change_detector.detect(previous_snapshot, current_files)

        scanned_at = self._utc_now_iso()

        current_snapshot = RepoSnapshot(
            repo_root=repo_root,
            scanned_at=scanned_at,
            files=current_files,
        )

        self._snapshot_store.save(current_snapshot)

        return IngestionResult(
            repo_root=repo_root,
            scanned_at=scanned_at,
            files=current_files,
            changes=changes,
        )

    def _utc_now_iso(self) -> str:
        """
        Return the current UTC timestamp as an ISO-8601 string.

        Returns:
            UTC timestamp string.
        """
        return datetime.now(timezone.utc).isoformat()


__all__ = ["IngestionService"]