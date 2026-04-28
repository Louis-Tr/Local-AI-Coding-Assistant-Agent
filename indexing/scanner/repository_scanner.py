from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from .file_hasher import FileHasher
from .ignore_matcher import IgnoreMatcher
from .language_resolver import LanguageResolver
from .models import (
    DeletedFileRecord,
    DeletedFsNodeRecord,
    FileRecord,
    FileSnapshot,
    FileStatus,
    FsNodeRecord,
    FsNodeSnapshot,
    FsNodeType,
    ScanResult,
    ScanStats,
)

logger = logging.getLogger(__name__)


class RepositoryScanner:
    """Scan layer only: exact fs tree + indexable file states. No parsing. No SQLite."""

    def __init__(
        self,
        *,
        ignore_matcher: IgnoreMatcher | None = None,
        language_resolver: LanguageResolver | None = None,
        file_hasher: FileHasher | None = None,
        max_hash_file_size_bytes: int | None = None,
    ) -> None:
        self.ignore_matcher = ignore_matcher or IgnoreMatcher()
        self.language_resolver = language_resolver or LanguageResolver()
        self.file_hasher = file_hasher or FileHasher()
        self.max_hash_file_size_bytes = max_hash_file_size_bytes

    def scan(
        self,
        repo_root: Path,
        previous_nodes_by_path: Mapping[str, FsNodeSnapshot] | None = None,
        previous_files_by_path: Mapping[str, FileSnapshot] | None = None,
    ) -> ScanResult:
        previous_nodes = self._normalize_previous(previous_nodes_by_path, previous_files_by_path)
        repo_root = repo_root.resolve()
        if not repo_root.exists():
            raise FileNotFoundError(f"Repository root does not exist: {repo_root}")
        if not repo_root.is_dir():
            raise NotADirectoryError(f"Repository root is not a directory: {repo_root}")

        patterns = self.ignore_matcher.load_patterns(repo_root)
        fs_nodes: list[FsNodeRecord] = []
        indexable_files: list[FileRecord] = []
        warnings: list[str] = []
        seen: set[str] = set()
        stats = ScanStats()

        root = self._build_dir(repo_root, repo_root, previous_nodes.get("."), True)
        fs_nodes.append(root)
        seen.add(".")
        stats = self._inc_node(stats, root)

        stack = [repo_root]
        while stack:
            current = stack.pop()
            stats = replace(stats, visited_dirs=stats.visited_dirs + 1)
            try:
                entries = sorted(current.iterdir(), key=lambda p: p.name.casefold())
            except OSError as exc:
                warnings.append(f"Failed to list directory {current}: {exc}")
                continue

            dirs: list[Path] = []
            for entry in entries:
                rel = entry.relative_to(repo_root).as_posix()
                try:
                    if entry.is_symlink():
                        stats = replace(stats, skipped_files=stats.skipped_files + 1)
                        continue
                    is_dir = entry.is_dir()
                    is_file = entry.is_file()
                    if not is_dir and not is_file:
                        stats = replace(stats, skipped_files=stats.skipped_files + 1)
                        continue
                    ignored = self.ignore_matcher.is_ignored(rel, is_dir, patterns)
                    if ignored:
                        if is_dir and self.ignore_matcher.may_contain_reincluded_child(rel, patterns):
                            dirs.append(entry)
                        else:
                            stats = replace(
                                stats,
                                skipped_dirs=stats.skipped_dirs + int(is_dir),
                                skipped_files=stats.skipped_files + int(is_file),
                            )
                            continue
                    if is_dir:
                        record = self._build_dir(entry, repo_root, previous_nodes.get(rel), False)
                        fs_nodes.append(record)
                        seen.add(rel)
                        stats = self._inc_node(stats, record)
                        dirs.append(entry)
                        continue
                    stats = replace(stats, visited_files=stats.visited_files + 1)
                    node, file_record, stats = self._build_file(entry, repo_root, previous_nodes.get(rel), stats)
                    fs_nodes.append(node)
                    seen.add(rel)
                    stats = self._inc_node(stats, node)
                    if file_record is None:
                        stats = replace(stats, unsupported_files=stats.unsupported_files + 1)
                    else:
                        indexable_files.append(file_record)
                        stats = self._inc_file(stats, file_record.status)
                except OSError as exc:
                    warnings.append(f"Failed to scan entry {rel}: {exc}")
            stack.extend(reversed(dirs))

        deleted_nodes = tuple(self._detect_deleted(previous_nodes, seen))
        deleted_files = tuple(
            DeletedFileRecord(d.path, d.previous_content_hash or "", d.language, d.file_role)
            for d in deleted_nodes
            if str(d.node_type) == FsNodeType.FILE.value and d.is_indexed
        )
        fs_nodes.sort(key=lambda n: (n.path.count("/"), n.path))
        indexable_files.sort(key=lambda f: f.path)
        stats = replace(
            stats,
            emitted_files=sum(1 for n in fs_nodes if n.node_type == FsNodeType.FILE),
            indexable_files=len(indexable_files),
            deleted_nodes=len(deleted_nodes),
            deleted_files=len(deleted_files),
        )
        return ScanResult(str(repo_root), tuple(fs_nodes), tuple(indexable_files), deleted_nodes, deleted_files, stats, tuple(warnings))

    def _normalize_previous(
        self,
        nodes: Mapping[str, FsNodeSnapshot] | None,
        files: Mapping[str, FileSnapshot] | None,
    ) -> dict[str, FsNodeSnapshot]:
        if nodes is not None:
            return dict(nodes)
        out: dict[str, FsNodeSnapshot] = {}
        for path, f in (files or {}).items():
            out[path] = FsNodeSnapshot(
                f.path,
                FsNodeType.FILE,
                f.content_hash,
                f.size_bytes,
                f.last_modified_ms,
                f.language,
                f.file_role,
                True,
            )
        return out

    def _build_dir(self, path: Path, repo_root: Path, previous: FsNodeSnapshot | None, is_root: bool) -> FsNodeRecord:
        rel = "." if is_root else path.relative_to(repo_root).as_posix()
        return FsNodeRecord(
            path=rel,
            absolute_path=str(path.resolve()),
            parent_path=None if is_root else self._parent(rel),
            name="." if is_root else path.name,
            node_type=FsNodeType.DIRECTORY,
            status=FileStatus.NEW if previous is None else FileStatus.UNCHANGED,
        )

    def _build_file(
        self,
        path: Path,
        repo_root: Path,
        previous: FsNodeSnapshot | None,
        stats: ScanStats,
    ) -> tuple[FsNodeRecord, FileRecord | None, ScanStats]:
        stat = path.stat()
        rel = path.relative_to(repo_root).as_posix()
        lang = self.language_resolver.resolve(path)
        role = self.language_resolver.infer_file_role(rel, lang)
        size = stat.st_size
        modified_ms = int(stat.st_mtime_ns / 1_000_000)
        modified_iso = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
        should_hash = lang is not None and (self.max_hash_file_size_bytes is None or size <= self.max_hash_file_size_bytes)
        content_hash: str | None = None
        if should_hash:
            if previous and previous.size_bytes == size and previous.last_modified_ms == modified_ms and previous.content_hash:
                content_hash = previous.content_hash
                status = FileStatus.UNCHANGED
                stats = replace(stats, hash_reused=stats.hash_reused + 1)
            else:
                content_hash = self.file_hasher.hash_file(path)
                stats = replace(stats, hash_computed=stats.hash_computed + 1)
                status = FileStatus.NEW if previous is None else FileStatus.UNCHANGED if previous.content_hash == content_hash else FileStatus.CHANGED
        else:
            status = FileStatus.NEW if previous is None else FileStatus.CHANGED if previous.size_bytes != size or previous.last_modified_ms != modified_ms else FileStatus.UNCHANGED
        node = FsNodeRecord(
            rel,
            str(path.resolve()),
            self._parent(rel),
            path.name,
            FsNodeType.FILE,
            path.suffix.casefold(),
            lang,
            role,
            size,
            modified_ms,
            modified_iso,
            content_hash,
            bool(should_hash),
            status,
        )
        file_record = None
        if node.is_indexed and lang and content_hash:
            file_record = FileRecord(
                rel,
                str(path.resolve()),
                node.parent_path,
                path.name,
                path.suffix.casefold(),
                lang,
                role,
                size,
                modified_ms,
                modified_iso,
                content_hash,
                status,
            )
        return node, file_record, stats

    def _detect_deleted(self, previous: Mapping[str, FsNodeSnapshot], seen: set[str]) -> list[DeletedFsNodeRecord]:
        return [
            DeletedFsNodeRecord(p.path, p.node_type, p.content_hash, p.language, p.file_role, p.is_indexed)
            for path, p in sorted(previous.items())
            if path not in seen
        ]

    def _parent(self, rel: str) -> str:
        parent = Path(rel).parent.as_posix()
        return "." if parent == "." else parent

    def _inc_node(self, stats: ScanStats, record: FsNodeRecord) -> ScanStats:
        stats = replace(stats, emitted_dirs=stats.emitted_dirs + int(record.node_type == FsNodeType.DIRECTORY))
        if record.status == FileStatus.NEW:
            return replace(stats, new_nodes=stats.new_nodes + 1)
        if record.status == FileStatus.CHANGED:
            return replace(stats, changed_nodes=stats.changed_nodes + 1)
        return replace(stats, unchanged_nodes=stats.unchanged_nodes + 1)

    def _inc_file(self, stats: ScanStats, status: FileStatus) -> ScanStats:
        if status == FileStatus.NEW:
            return replace(stats, new_files=stats.new_files + 1)
        if status == FileStatus.CHANGED:
            return replace(stats, changed_files=stats.changed_files + 1)
        return replace(stats, unchanged_files=stats.unchanged_files + 1)
