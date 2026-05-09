from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from .models import IndexingConfig

_LANGUAGE_BY_EXT = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascriptreact",
    ".ts": "typescript",
    ".tsx": "typescriptreact",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".cs": "csharp",
    ".php": "php",
    ".rb": "ruby",
    ".kt": "kotlin",
    ".swift": "swift",
    ".sql": "sql",
    ".prisma": "prisma",
    ".graphql": "graphql",
    ".gql": "graphql",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".md": "markdown",
}

_LANGUAGE_BY_FILENAME = {
    "Dockerfile": "dockerfile",
    "docker-compose.yml": "yaml",
    "docker-compose.yaml": "yaml",
    ".env.example": "dotenv",
    ".env.sample": "dotenv",
}


@dataclass(slots=True)
class ScannedFile:
    abs_path: Path
    rel_path: str
    language: str
    source_hash: str
    size_bytes: int
    mtime_ns: int


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class RepositoryScanner:
    def __init__(self, config: IndexingConfig) -> None:
        self.config = config

    def scan(self) -> list[ScannedFile]:
        repo = self.config.repo_path.resolve()
        files: list[ScannedFile] = []

        for path in repo.rglob("*"):
            if not path.is_file():
                continue

            rel_parts = path.relative_to(repo).parts
            if any(part in self.config.ignore_dirs for part in rel_parts):
                continue

            suffix = path.suffix.lower()
            name = path.name
            if suffix not in self.config.include_extensions and name not in self.config.include_filenames:
                continue

            stat = path.stat()
            if stat.st_size > self.config.max_file_bytes:
                continue

            rel_path = path.relative_to(repo).as_posix()
            files.append(
                ScannedFile(
                    abs_path=path,
                    rel_path=rel_path,
                    language=_LANGUAGE_BY_FILENAME.get(name, _LANGUAGE_BY_EXT.get(suffix, "unknown")),
                    source_hash=hash_file(path),
                    size_bytes=stat.st_size,
                    mtime_ns=stat.st_mtime_ns,
                )
            )

        return sorted(files, key=lambda f: f.rel_path)
