"""
Snapshot store for the ingestion layer.

This module persists and loads repository snapshots as JSON files.

Responsibilities:
- serialize RepoSnapshot to disk
- deserialize RepoSnapshot from disk
- provide a stable snapshot file path per repository

Non-responsibilities:
- repository scanning
- hashing
- change detection
- AST parsing
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from .constants import (
    DEFAULT_SNAPSHOT_DIR_NAME,
    DEFAULT_SNAPSHOT_FILE_EXTENSION,
)
from .interfaces import SnapshotStoreProtocol
from .models import FileRecord, RepoSnapshot


class JsonSnapshotStore(SnapshotStoreProtocol):
    """
    JSON-backed snapshot store for ingestion V1.

    Each repository gets a stable snapshot file name derived from its resolved
    root path.
    """

    def __init__(
        self,
        storage_dir: str = DEFAULT_SNAPSHOT_DIR_NAME,
        file_extension: str = DEFAULT_SNAPSHOT_FILE_EXTENSION,
    ) -> None:
        """
        Initialize the snapshot store.

        Args:
            storage_dir:
                Directory where snapshot files are stored.

            file_extension:
                File extension used for persisted snapshots.
                Usually '.json'.
        """
        if not storage_dir:
            raise ValueError("storage_dir must be a non-empty string")

        if not file_extension.startswith("."):
            raise ValueError("file_extension must start with '.'")

        self._storage_dir = Path(storage_dir)
        self._file_extension = file_extension

    def load(self, repo_root: str) -> RepoSnapshot | None:
        """
        Load the previously saved snapshot for the repository.

        Args:
            repo_root:
                Repository root path.

        Returns:
            A RepoSnapshot if found, otherwise None.

        Raises:
            OSError:
                If the file exists but cannot be read.

            json.JSONDecodeError:
                If the snapshot file contains invalid JSON.

            KeyError / TypeError:
                If the JSON structure is invalid.
        """
        snapshot_path = self._snapshot_path(repo_root)

        if not snapshot_path.exists():
            return None

        with snapshot_path.open("r", encoding="utf-8") as file_obj:
            payload = json.load(file_obj)

        return self._deserialize_snapshot(payload)

    def save(self, snapshot: RepoSnapshot) -> None:
        """
        Persist the given repository snapshot.

        Args:
            snapshot:
                Snapshot to save.

        Raises:
            OSError:
                If the snapshot cannot be written.
        """
        snapshot_path = self._snapshot_path(snapshot.repo_root)
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)

        payload = asdict(snapshot)

        with snapshot_path.open("w", encoding="utf-8") as file_obj:
            json.dump(payload, file_obj, ensure_ascii=False, indent=2)

    def _snapshot_path(self, repo_root: str) -> Path:
        """
        Build the stable snapshot file path for the repository.

        Args:
            repo_root:
                Repository root path.

        Returns:
            Full path to the snapshot JSON file.
        """
        normalized_root = str(Path(repo_root).resolve())
        repo_hash = hashlib.sha256(normalized_root.encode("utf-8")).hexdigest()

        file_name = f"{repo_hash}{self._file_extension}"
        return self._storage_dir / file_name

    def _deserialize_snapshot(self, payload: dict) -> RepoSnapshot:
        """
        Convert raw JSON data into a RepoSnapshot.

        Args:
            payload:
                Parsed JSON dictionary.

        Returns:
            A RepoSnapshot instance.
        """
        files = [
            FileRecord(
                path=file_data["path"],
                absolute_path=file_data["absolute_path"],
                extension=file_data["extension"],
                language=file_data["language"],
                size=file_data["size"],
                hash=file_data["hash"],
                last_modified_ms=file_data["last_modified_ms"],
            )
            for file_data in payload.get("files", [])
        ]

        return RepoSnapshot(
            repo_root=payload["repo_root"],
            scanned_at=payload["scanned_at"],
            files=files,
        )


__all__ = ["JsonSnapshotStore"]