"""
Ignore manager for the ingestion layer.

This module contains the default path filtering logic used during repository
scanning.

Responsibilities:
- ignore known junk directories
- ignore binary/media/generated files
- ignore hidden temp files
- ignore files above configured size limit

Non-responsibilities:
- language detection
- hashing
- snapshot persistence
- AST parsing
"""

from __future__ import annotations

from pathlib import Path

from .constants import (
    DEFAULT_MAX_FILE_SIZE_BYTES,
    IGNORED_DIR_NAMES,
    IGNORED_EXACT_FILE_NAMES,
    IGNORED_FILE_EXTENSIONS,
    IGNORED_FILE_PREFIXES,
    IGNORED_FILE_SUFFIXES,
    ALLOWED_HIDDEN_FILE_NAMES,
)
from .interfaces import IgnoreManagerProtocol


class IgnoreManager(IgnoreManagerProtocol):
    """
    Default implementation of repository path filtering.

    Filtering is intentionally simple and deterministic in V1:
    - skip directories by exact name
    - skip files by exact name
    - skip files by extension
    - skip hidden/temp files
    - skip oversized files
    """

    def __init__(
        self,
        ignored_dir_names: set[str] | None = None,
        ignored_file_extensions: set[str] | None = None,
        ignored_exact_file_names: set[str] | None = None,
        ignored_file_prefixes: tuple[str, ...] | None = None,
        ignored_file_suffixes: tuple[str, ...] | None = None,
        max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
    ) -> None:
        """
        Initialize the ignore manager with configurable defaults.

        Args:
            ignored_dir_names:
                Directory names to skip anywhere in the repository tree.

            ignored_file_extensions:
                File extensions to skip. Extensions should be lowercase and
                include the leading dot where applicable.

            ignored_exact_file_names:
                Exact file names to skip.

            ignored_file_prefixes:
                File name prefixes that indicate hidden or temporary files.

            ignored_file_suffixes:
                File name suffixes that indicate temporary or backup files.

            max_file_size_bytes:
                Maximum file size allowed for ingestion. Files larger than this
                are ignored.
        """
        self._ignored_dir_names = {
            name.casefold() for name in (ignored_dir_names or IGNORED_DIR_NAMES)
        }
        self._ignored_file_extensions = {
            ext.casefold()
            for ext in (ignored_file_extensions or IGNORED_FILE_EXTENSIONS)
        }
        self._ignored_exact_file_names = {
            name.casefold()
            for name in (ignored_exact_file_names or IGNORED_EXACT_FILE_NAMES)
        }
        self._ignored_file_prefixes = ignored_file_prefixes or IGNORED_FILE_PREFIXES
        self._ignored_file_suffixes = ignored_file_suffixes or IGNORED_FILE_SUFFIXES
        self._max_file_size_bytes = max_file_size_bytes

    def should_ignore(self, path: Path, repo_root: Path) -> bool:
        """
        Return True if the given path should be skipped.

        Rules:
        1. Ignore known junk directories anywhere in the path.
        2. Ignore exact junk file names.
        3. Ignore binary/media/generated extensions.
        4. Ignore hidden/temp files.
        5. Ignore oversized files.
        6. Ignore anything outside the repository root.

        Args:
            path:
                File or directory path to evaluate.

            repo_root:
                Repository root currently being scanned.

        Returns:
            True if the path should be skipped, otherwise False.
        """
        try:
            relative_parts = path.relative_to(repo_root).parts
        except ValueError:
            return True

        if self._contains_ignored_dir(relative_parts):
            return True

        if path.is_dir():
            return self._is_ignored_dir(path)

        if self._is_ignored_exact_file_name(path):
            return True

        if self._is_ignored_extension(path):
            return True

        if self._is_hidden_temp_file(path):
            return True

        if self._is_too_large(path):
            return True

        return False

    def _contains_ignored_dir(self, relative_parts: tuple[str, ...]) -> bool:
        """
        Return True if any directory segment is in the ignored directory set.

        Args:
            relative_parts:
                Parts of the path relative to the repository root.

        Returns:
            True if an ignored directory name is present.
        """
        if not relative_parts:
            return False

        for part in relative_parts[:-1]:
            if part.casefold() in self._ignored_dir_names:
                return True
        return False

    def _is_ignored_dir(self, path: Path) -> bool:
        """
        Return True if the directory name itself should be ignored.

        Args:
            path:
                Directory path.

        Returns:
            True if the directory name matches an ignored name.
        """
        return path.name.casefold() in self._ignored_dir_names

    def _is_ignored_exact_file_name(self, path: Path) -> bool:
        """
        Return True if the file name matches an ignored exact file name.

        Args:
            path:
                File path.

        Returns:
            True if the file name should be ignored exactly.
        """
        return path.name.casefold() in self._ignored_exact_file_names

    def _is_ignored_extension(self, path: Path) -> bool:
        """
        Return True if the file has an ignored extension pattern.

        This method supports both normal suffix matching and compound patterns
        such as '.min.js'.

        Args:
            path:
                File path.

        Returns:
            True if the file extension is ignored.
        """
        suffixes = [suffix.casefold() for suffix in path.suffixes]
        full_suffix = "".join(suffixes)
        last_suffix = suffixes[-1] if suffixes else ""

        return (
            full_suffix in self._ignored_file_extensions
            or last_suffix in self._ignored_file_extensions
        )

    def _is_hidden_temp_file(self, path: Path) -> bool:
        """
        Return True if the file appears to be hidden, temporary, or a backup file.

        Notes:
        - Prefix '.' is common for hidden files on Unix-like systems.
        - Prefix '~' and suffixes like '.tmp' or '.bak' are common temp patterns.
        - Exact junk file names are handled separately.

        Args:
            path:
                File path.

        Returns:
            True if the file looks hidden or temporary.
        """
        name = path.name

        if name in ALLOWED_HIDDEN_FILE_NAMES:
            return False

        if name in {".", ".."}:
            return True

        if name.casefold() in self._ignored_exact_file_names:
            return True

        for prefix in self._ignored_file_prefixes:
            if name.startswith(prefix):
                return True

        for suffix in self._ignored_file_suffixes:
            if name.endswith(suffix):
                return True

        return False

    def _is_too_large(self, path: Path) -> bool:
        """
        Return True if the file exceeds the maximum allowed size.

        If file metadata cannot be read, this method fails closed and ignores
        the file to keep ingestion deterministic and safe.

        Args:
            path:
                File path.

        Returns:
            True if the file is larger than the configured size limit.
        """
        try:
            return path.stat().st_size > self._max_file_size_bytes
        except OSError:
            return True


__all__ = ["IgnoreManager"]
