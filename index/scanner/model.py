from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class FileStatus(str, Enum):
    ADDED = "added"
    MODIFIED = "modified"
    UNCHANGED = "unchanged"
    DELETED = "deleted"


class FileKind(str, Enum):
    SOURCE = "source"
    TEST = "test"
    CONFIG = "config"
    DOCUMENTATION = "documentation"
    ASSET = "asset"
    UNKNOWN = "unknown"


class Language(str, Enum):
    PYTHON = "python"
    TYPESCRIPT = "typescript"
    JAVASCRIPT = "javascript"
    JAVA = "java"
    SQL = "sql"
    JSON = "json"
    MARKDOWN = "markdown"
    YAML = "yaml"
    TOML = "toml"
    TEXT = "text"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class FileSnapshot:
    """
    Represents one file discovered by the scanner.

    Used to compare the current repository state against the previous
    indexed state for incremental indexing.
    """

    project_id: str

    relative_path: str
    absolute_path: str

    language: Language
    file_kind: FileKind

    size_bytes: int
    source_hash: str
    modified_at: int

    is_binary: bool
    is_indexable: bool


@dataclass(frozen=True, slots=True)
class FileChange:
    """
    Represents the scanner's decision for one file.

    Used by the build pipeline to decide whether a file should be
    extracted, skipped, or removed from the index.
    """

    project_id: str

    relative_path: str
    status: FileStatus

    current_snapshot: FileSnapshot
    previous_source_hash: str
    previous_modified_at: int


@dataclass(frozen=True, slots=True)
class DeletedFile:
    """
    Represents a file that existed in the previous index but no longer
    exists in the repository.
    """

    project_id: str
    relative_path: str

    previous_source_hash: str
    previous_modified_at: int


@dataclass(frozen=True, slots=True)
class IgnoredPath:
    """
    Represents a path skipped by scanner ignore rules.
    """

    relative_path: str
    absolute_path: str

    reason: str
    matched_pattern: str


@dataclass(frozen=True, slots=True)
class ScanResult:
    """
    Represents the full output of one repository scan.

    This is the scanner boundary object passed into the indexing pipeline.
    """

    project_id: str
    repo_root: str

    added_files: tuple[FileChange, ...]
    modified_files: tuple[FileChange, ...]
    unchanged_files: tuple[FileChange, ...]
    deleted_files: tuple[DeletedFile, ...]

    ignored_paths: tuple[IgnoredPath, ...]

    scanned_count: int
    indexable_count: int
    ignored_count: int

    started_at: int
    completed_at: int