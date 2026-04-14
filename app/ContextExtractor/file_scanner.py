from __future__ import annotations

from pathlib import Path
from typing import Iterable
from .context_type import SourceFile, ExtractionSource


class ProjectFileScanner:
    """
    Scan a project root and build SourceFile objects.
    """

    DEFAULT_EXCLUDED_DIRS = {
        ".git",
        "node_modules",
        ".next",
        "dist",
        "build",
        ".expo",
        ".turbo",
        "__pycache__",
        ".venv",
        "venv",
        ".idea",
        ".vscode",
        "coverage",
    }

    DEFAULT_EXCLUDED_FILE_SUFFIXES = {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".svg",
        ".ico",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".mp4",
        ".mp3",
        ".woff",
        ".woff2",
        ".ttf",
        ".lock",
    }

    def __init__(
        self,
        *,
        excluded_dirs: set[str] | None = None,
        excluded_suffixes: set[str] | None = None,
        max_file_size_bytes: int = 250_000,
    ) -> None:
        self.excluded_dirs = excluded_dirs or self.DEFAULT_EXCLUDED_DIRS
        self.excluded_suffixes = excluded_suffixes or self.DEFAULT_EXCLUDED_FILE_SUFFIXES
        self.max_file_size_bytes = max_file_size_bytes

    def scan(self, project_root: str | Path, project_name: str | None = None) -> ExtractionSource:
        root = Path(project_root).resolve()

        if not root.exists():
            raise FileNotFoundError(f"Project root does not exist: {root}")

        if not root.is_dir():
            raise NotADirectoryError(f"Project root is not a directory: {root}")

        files: list[SourceFile] = []

        for path in root.rglob("*"):
            if not path.is_file():
                continue

            if self._should_skip(path, root):
                continue

            try:
                if path.stat().st_size > self.max_file_size_bytes:
                    continue

                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue

            relative_path = path.relative_to(root).as_posix()
            files.append(SourceFile(path=relative_path, content=content))

        return ExtractionSource(
            project_name=project_name or root.name,
            files=files,
        )

    def _should_skip(self, path: Path, root: Path) -> bool:
        relative_parts = path.relative_to(root).parts

        if any(part in self.excluded_dirs for part in relative_parts[:-1]):
            return True

        if path.suffix.lower() in self.excluded_suffixes:
            return True

        return False