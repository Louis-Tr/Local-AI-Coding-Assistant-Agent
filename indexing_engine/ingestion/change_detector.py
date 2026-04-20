"""
Change detector for the ingestion layer.

This module compares a previous repository snapshot with the current scan result
and computes which files are new, changed, deleted, or unchanged.

Responsibilities:
- compare previous and current file states
- classify file paths into change buckets
- keep comparison deterministic and path-based

Non-responsibilities:
- repository scanning
- hashing
- snapshot persistence
- AST parsing
"""

from __future__ import annotations

from .interfaces import ChangeDetectorProtocol
from .models import ChangeSet, FileRecord, RepoSnapshot


class ChangeDetector(ChangeDetectorProtocol):
    """
    Default change detector for ingestion V1.

    Comparison rules:
    - path not in previous -> new
    - same path, different hash -> changed
    - path missing in current -> deleted
    - same path, same hash -> unchanged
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
        current_map = self._to_map(current_files)

        if previous is None:
            new_files = sorted(current_map.keys())
            return ChangeSet(
                new_files=new_files,
                changed_files=[],
                deleted_files=[],
                unchanged_files=[],
            )

        previous_map = self._to_map(previous.files)

        new_files: list[str] = []
        changed_files: list[str] = []
        deleted_files: list[str] = []
        unchanged_files: list[str] = []

        current_paths = set(current_map.keys())
        previous_paths = set(previous_map.keys())

        for path in sorted(current_paths - previous_paths):
            new_files.append(path)

        for path in sorted(previous_paths - current_paths):
            deleted_files.append(path)

        for path in sorted(current_paths & previous_paths):
            previous_record = previous_map[path]
            current_record = current_map[path]

            if previous_record.hash != current_record.hash:
                changed_files.append(path)
            else:
                unchanged_files.append(path)

        return ChangeSet(
            new_files=new_files,
            changed_files=changed_files,
            deleted_files=deleted_files,
            unchanged_files=unchanged_files,
        )

    def _to_map(self, files: list[FileRecord]) -> dict[str, FileRecord]:
        """
        Convert a list of file records into a map keyed by relative path.

        Args:
            files:
                File records to index by path.

        Returns:
            Dictionary of relative path -> FileRecord.
        """
        return {file_record.path: file_record for file_record in files}


__all__ = ["ChangeDetector"]
