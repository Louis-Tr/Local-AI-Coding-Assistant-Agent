"""
Repository scanner for the ingestion layer.

This module walks the repository, filters unsupported or ignored paths, and
builds normalized FileRecord objects for supported files.

Responsibilities:
- traverse repository files
- apply ignore rules
- keep only supported files
- collect file metadata
- hash file contents
- return deterministic file records

Non-responsibilities:
- snapshot persistence
- change detection
- AST parsing
- indexing
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from .interfaces import (
    FileHasherProtocol,
    IgnoreManagerProtocol,
    LanguageDetectorProtocol,
)
from .models import FileRecord

logger = logging.getLogger(__name__)


class RepoScanner:
    """
    Default repository scanner for ingestion V1.

    The scanner is intentionally simple:
    - recursively walk the repository root
    - skip ignored directories and files
    - keep only language-supported files
    - build normalized file records
    """

    def __init__(
        self,
        ignore_manager: IgnoreManagerProtocol,
        language_detector: LanguageDetectorProtocol,
        file_hasher: FileHasherProtocol,
    ) -> None:
        """
        Initialize the repository scanner.

        Args:
            ignore_manager:
                Component responsible for deciding whether a path should be skipped.

            language_detector:
                Component responsible for mapping file paths to normalized
                language names.

            file_hasher:
                Component responsible for computing stable file content hashes.
        """
        self._ignore_manager = ignore_manager
        self._language_detector = language_detector
        self._file_hasher = file_hasher

    def scan(
        self,
        repo_root: str,
        previous_files_by_path: dict[str, FileRecord] | None = None,
    ) -> list[FileRecord]:
        """
        Scan the repository and return normalized file records.

        Args:
            repo_root:
                Root path of the repository to scan.

        Returns:
            A sorted list of FileRecord objects for supported files.

        Raises:
            FileNotFoundError:
                If the repository root does not exist.

            NotADirectoryError:
                If the repository root is not a directory.
        """
        repo_root_path = Path(repo_root).resolve()

        if not repo_root_path.exists():
            raise FileNotFoundError(f"repository root does not exist: {repo_root}")

        if not repo_root_path.is_dir():
            raise NotADirectoryError(f"repository root is not a directory: {repo_root}")

        records: list[FileRecord] = []

        for file_path in self._walk_files(repo_root_path):
            if not self._language_detector.is_supported(file_path):
                continue

            previous_record = None
            if previous_files_by_path is not None:
                relative_path = file_path.relative_to(repo_root_path).as_posix()
                previous_record = previous_files_by_path.get(relative_path)

            try:
                record = self._build_file_record(
                    file_path, repo_root_path, previous_record
                )
            except OSError as exc:
                logger.warning("Skipping unreadable file %s: %s", file_path, exc)
                continue

            records.append(
                self._build_file_record(file_path, repo_root_path, previous_record)
            )

        records.sort(key=lambda record: record.path)
        return records

    def _walk_files(self, repo_root: Path) -> list[Path]:
        """
        Walk the repository and return candidate file paths.

        Notes:
        - ignored directories are pruned early during traversal
        - ignored files are skipped before record construction

        Args:
            repo_root:
                Absolute repository root path.

        Returns:
            A list of file paths that passed ignore filtering.
        """
        candidates: list[Path] = []

        for root, dirnames, filenames in os.walk(repo_root, topdown=True):
            root_path = Path(root)

            dirnames[:] = [
                dirname
                for dirname in dirnames
                if not self._ignore_manager.should_ignore(
                    root_path / dirname, repo_root
                )
            ]

            for filename in filenames:
                path = root_path / filename
                if self._ignore_manager.should_ignore(path, repo_root):
                    continue
                candidates.append(path)

        return candidates

    def _build_file_record(
        self,
        path: Path,
        repo_root: Path,
        previous_record: FileRecord | None = None,
    ) -> FileRecord:
        stat_result = path.stat()

        relative_path = path.relative_to(repo_root).as_posix()
        absolute_path = str(path.resolve())
        extension = path.suffix.casefold()
        language = self._language_detector.detect(path)

        size = stat_result.st_size
        last_modified_ms = int(stat_result.st_mtime * 1000)

        if (
            previous_record is not None
            and previous_record.size == size
            and previous_record.last_modified_ms == last_modified_ms
        ):
            file_hash = previous_record.hash
        else:
            file_hash = self._file_hasher.hash_file(path)

        return FileRecord(
            path=relative_path,
            absolute_path=absolute_path,
            extension=extension,
            language=language,
            size=size,
            hash=file_hash,
            last_modified_ms=last_modified_ms,
        )


__all__ = ["RepoScanner"]
