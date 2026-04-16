"""
Data models for the ingestion layer.

This module defines the core normalized records produced and consumed by the
ingestion pipeline.

Design goals:
- Keep models simple and deterministic.
- Represent repository scan results in a normalized form.
- Make change detection and snapshot persistence straightforward.
- Avoid parser- or index-specific concerns in this layer.

The ingestion layer should only answer:
1. What files exist?
2. Which files matter?
3. What changed since the last scan?
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final


UNKNOWN_LANGUAGE: Final[str] = "unknown"


@dataclass(slots=True, frozen=True)
class FileRecord:
    """
    Normalized representation of a single repository file.

    Attributes:
        path:
            File path relative to the repository root.
            Example: "src/ingestion/models.py"

        absolute_path:
            Absolute path on disk.
            Example: "/Users/me/project/src/ingestion/models.py"

        extension:
            Lowercased file extension including the leading dot.
            Example: ".py"

        language:
            Normalized language name detected from the file extension.
            Example: "python", "typescript", "json"

        size:
            File size in bytes.

        hash:
            Stable content hash of the file, typically SHA-256.

        last_modified_ms:
            Last modified timestamp in milliseconds since Unix epoch.
    """

    path: str
    absolute_path: str
    extension: str
    language: str
    size: int
    hash: str
    last_modified_ms: int

    def is_supported(self) -> bool:
        """
        Return whether this file has a recognized language.

        Returns:
            True if language is not "unknown", else False.
        """
        return self.language != UNKNOWN_LANGUAGE


@dataclass(slots=True, frozen=True)
class RepoSnapshot:
    """
    Persistent snapshot of a repository scan.

    A snapshot represents the full set of normalized file records at a specific
    point in time. It is used to compare the current repository state against a
    previous scan.

    Attributes:
        repo_root:
            Absolute or normalized repository root path.

        scanned_at:
            ISO-8601 UTC timestamp of when the scan completed.

        files:
            Full list of normalized file records discovered during the scan.
    """

    repo_root: str
    scanned_at: str
    files: list[FileRecord] = field(default_factory=list)

    def file_count(self) -> int:
        """
        Return the number of files in this snapshot.
        """
        return len(self.files)


@dataclass(slots=True, frozen=True)
class ChangeSet:
    """
    Result of comparing a previous snapshot to a current scan.

    Attributes:
        new_files:
            Relative paths that did not exist in the previous snapshot.

        changed_files:
            Relative paths that existed before but now have a different content hash.

        deleted_files:
            Relative paths that existed in the previous snapshot but are missing now.

        unchanged_files:
            Relative paths whose content hash did not change.
    """

    new_files: list[str] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)
    deleted_files: list[str] = field(default_factory=list)
    unchanged_files: list[str] = field(default_factory=list)

    def has_changes(self) -> bool:
        """
        Return True if any new, changed, or deleted files exist.
        """
        return bool(self.new_files or self.changed_files or self.deleted_files)

    def total_changed(self) -> int:
        """
        Return the total number of non-unchanged file changes.
        """
        return len(self.new_files) + len(self.changed_files) + len(self.deleted_files)


@dataclass(slots=True, frozen=True)
class IngestionResult:
    """
    Final output of the ingestion service.

    This object is the single public result returned by the ingestion layer.

    Attributes:
        repo_root:
            Repository root that was scanned.

        scanned_at:
            ISO-8601 UTC timestamp of the completed scan.

        files:
            Normalized file records produced from the current scan.

        changes:
            Change summary computed against the previous snapshot.
    """

    repo_root: str
    scanned_at: str
    files: list[FileRecord] = field(default_factory=list)
    changes: ChangeSet = field(default_factory=ChangeSet)

    def file_count(self) -> int:
        """
        Return the number of normalized files in the current scan.
        """
        return len(self.files)

    def changed_file_count(self) -> int:
        """
        Return the total number of files that are new, changed, or deleted.
        """
        return self.changes.total_changed()