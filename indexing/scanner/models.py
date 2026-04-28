from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Mapping


class FileStatus(StrEnum):
    NEW = "new"
    CHANGED = "changed"
    UNCHANGED = "unchanged"
    DELETED = "deleted"


class FsNodeType(StrEnum):
    DIRECTORY = "directory"
    FILE = "file"


@dataclass(frozen=True, slots=True)
class FsNodeSnapshot:
    path: str
    node_type: FsNodeType | str
    content_hash: str | None = None
    size_bytes: int | None = None
    last_modified_ms: int | None = None
    language: str | None = None
    file_role: str | None = None
    is_indexed: bool = False


@dataclass(frozen=True, slots=True)
class FileSnapshot:
    path: str
    content_hash: str
    size_bytes: int
    last_modified_ms: int | None = None
    language: str | None = None
    file_role: str | None = None


@dataclass(frozen=True, slots=True)
class FsNodeRecord:
    path: str
    absolute_path: str
    parent_path: str | None
    name: str
    node_type: FsNodeType
    extension: str | None = None
    language: str | None = None
    file_role: str | None = None
    size_bytes: int | None = None
    last_modified_ms: int | None = None
    modified_time_iso: str | None = None
    content_hash: str | None = None
    is_indexed: bool = False
    status: FileStatus = FileStatus.UNCHANGED


@dataclass(frozen=True, slots=True)
class FileRecord:
    path: str
    absolute_path: str
    parent_path: str | None
    name: str
    extension: str
    language: str
    file_role: str | None
    size_bytes: int
    last_modified_ms: int
    modified_time_iso: str
    content_hash: str
    status: FileStatus


@dataclass(frozen=True, slots=True)
class DeletedFsNodeRecord:
    path: str
    node_type: FsNodeType | str
    previous_content_hash: str | None = None
    language: str | None = None
    file_role: str | None = None
    is_indexed: bool = False
    status: FileStatus = FileStatus.DELETED


@dataclass(frozen=True, slots=True)
class DeletedFileRecord:
    path: str
    previous_content_hash: str
    language: str | None = None
    file_role: str | None = None
    status: FileStatus = FileStatus.DELETED


@dataclass(frozen=True, slots=True)
class ScanStats:
    visited_dirs: int = 0
    emitted_dirs: int = 0
    skipped_dirs: int = 0
    visited_files: int = 0
    emitted_files: int = 0
    skipped_files: int = 0
    indexable_files: int = 0
    unsupported_files: int = 0
    new_nodes: int = 0
    changed_nodes: int = 0
    unchanged_nodes: int = 0
    deleted_nodes: int = 0
    new_files: int = 0
    changed_files: int = 0
    unchanged_files: int = 0
    deleted_files: int = 0
    hash_reused: int = 0
    hash_computed: int = 0


@dataclass(frozen=True, slots=True)
class ScanResult:
    repo_root: str
    fs_nodes: tuple[FsNodeRecord, ...]
    indexable_files: tuple[FileRecord, ...]
    deleted_nodes: tuple[DeletedFsNodeRecord, ...]
    deleted_files: tuple[DeletedFileRecord, ...]
    stats: ScanStats
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def files(self) -> tuple[FileRecord, ...]:
        return self.indexable_files

    @property
    def changed_or_new_files(self) -> tuple[FileRecord, ...]:
        return tuple(f for f in self.indexable_files if f.status in {FileStatus.NEW, FileStatus.CHANGED})

    @property
    def fs_nodes_by_path(self) -> Mapping[str, FsNodeRecord]:
        return {n.path: n for n in self.fs_nodes}

    @property
    def files_by_path(self) -> Mapping[str, FileRecord]:
        return {f.path: f for f in self.indexable_files}
