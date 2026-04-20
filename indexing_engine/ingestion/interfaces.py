"""
Protocols for the ingestion layer.

This module defines the contracts between ingestion components so they remain
loosely coupled and easy to swap, test, and extend.

Why this file exists:
- Keeps concrete classes independent from each other.
- Makes unit testing easier with mocks or fake implementations.
- Allows future replacement of components without changing orchestration code.

These protocols describe behavior only. They do not contain implementation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .models import ChangeSet, FileRecord, RepoSnapshot


class IgnoreManagerProtocol(Protocol):
    """
    Contract for deciding whether a file or directory should be ignored.

    Implementations are responsible only for filtering paths.
    They should not perform hashing, language detection, or file parsing.
    """

    def should_ignore(self, path: Path, repo_root: Path) -> bool:
        """
        Return True if the given path should be skipped by ingestion.

        Args:
            path:
                File or directory path being evaluated.

            repo_root:
                Root path of the repository currently being scanned.

        Returns:
            True if the path should be ignored, otherwise False.
        """
        ...


class LanguageDetectorProtocol(Protocol):
    """
    Contract for detecting a normalized language from a file path.

    Implementations usually rely on file extension mapping in V1, but the
    contract stays generic so detection logic can evolve later.
    """

    def detect(self, path: Path) -> str:
        """
        Detect and return the normalized language name for the given file.

        Args:
            path:
                File path to inspect.

        Returns:
            A normalized language string such as:
            "python", "typescript", "javascript", "json", or "unknown".
        """
        ...

    def is_supported(self, path: Path) -> bool:
        """
        Return whether the file is supported by the ingestion layer.

        Args:
            path:
                File path to inspect.

        Returns:
            True if the file extension maps to a supported language.
        """
        ...


class FileHasherProtocol(Protocol):
    """
    Contract for generating a stable content hash for a file.

    Implementations should hash file contents, not file metadata.
    """

    def hash_file(self, path: Path) -> str:
        """
        Compute and return a stable hash for the given file.

        Args:
            path:
                File path to hash.

        Returns:
            A hash string, typically SHA-256 in hexadecimal form.
        """
        ...


class SnapshotStoreProtocol(Protocol):
    """
    Contract for persisting and loading repository snapshots.

    The snapshot store allows ingestion to compare current files against a
    previous scan and detect new, changed, and deleted files.
    """

    def load(self, repo_root: str) -> RepoSnapshot | None:
        """
        Load the previously saved snapshot for the repository, if it exists.

        Args:
            repo_root:
                Repository root identifier or path.

        Returns:
            A RepoSnapshot if one exists, otherwise None.
        """
        ...

    def save(self, snapshot: RepoSnapshot) -> None:
        """
        Persist the given repository snapshot.

        Args:
            snapshot:
                Snapshot to save.
        """
        ...


class RepoScannerProtocol(Protocol):
    """
    Contract for scanning a repository and producing normalized file records.

    The scanner coordinates traversal, filtering, language detection, metadata
    collection, and hashing, then returns FileRecord objects.
    """

    def scan(self, repo_root: str) -> list[FileRecord]:
        """
        Scan the repository and return normalized file records.

        Args:
            repo_root:
                Root path of the repository to scan.

        Returns:
            A list of normalized FileRecord objects for supported files.
        """
        ...


class ChangeDetectorProtocol(Protocol):
    """
    Contract for comparing a previous snapshot to current files.

    Implementations compute the set of new, changed, deleted, and unchanged
    file paths.
    """

    def detect(
        self,
        previous: RepoSnapshot | None,
        current_files: list[FileRecord],
    ) -> ChangeSet:
        """
        Compare the previous snapshot against current file records.

        Args:
            previous:
                Previously saved snapshot, or None if this is the first scan.

            current_files:
                File records produced by the current scan.

        Returns:
            A ChangeSet describing how the repository changed.
        """
        ...
