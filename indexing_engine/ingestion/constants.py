"""
Shared constants for the ingestion layer.

This module centralizes the default configuration used by ingestion components.

Why this file exists:
- Keeps default values in one place.
- Prevents hardcoded strings from being scattered across the codebase.
- Makes the ingestion layer easier to tune and extend.

V1 scope:
- supported source file extensions
- ignored directory names
- ignored file extensions
- ignored exact file names
- hashing defaults
- snapshot storage defaults

Important:
These are defaults for the ingestion layer only.
They should remain simple, deterministic, and easy to override.
"""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# Language detection
# ---------------------------------------------------------------------------

UNKNOWN_LANGUAGE: Final[str] = "unknown"

SUPPORTED_EXTENSIONS: Final[dict[str, str]] = {
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".py": "python",
    ".java": "java",
    ".json": "json",
    ".sql": "sql",
    ".md": "markdown",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".env": "dotenv",
    ".sh": "shell",
    ".bash": "shell",
}


# ---------------------------------------------------------------------------
# Repository scanning and filtering
# ---------------------------------------------------------------------------

IGNORED_DIR_NAMES: Final[set[str]] = {
    ".git",
    ".super_agent",
    ".hg",
    ".svn",
    ".idea",
    ".vscode",
    ".next",
    ".nuxt",
    ".turbo",
    ".parcel-cache",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    "coverage",
    "out",
    "target",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".cache",
    ".gradle",
}

IGNORED_FILE_EXTENSIONS: Final[set[str]] = {
    # Images
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".ico",
    ".webp",
    ".svg",
    ".tif",
    ".tiff",
    # Audio / video
    ".mp3",
    ".wav",
    ".ogg",
    ".mp4",
    ".mov",
    ".avi",
    ".mkv",
    ".webm",
    # Archives
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
    # Binary / compiled artifacts
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".o",
    ".obj",
    ".a",
    ".lib",
    ".class",
    ".jar",
    ".war",
    # Documents
    ".pdf",
    ".doc",
    ".docx",
    ".ppt",
    ".pptx",
    ".xls",
    ".xlsx",
    # Fonts
    ".ttf",
    ".otf",
    ".woff",
    ".woff2",
    # Misc large / generated / lock files not useful for ingestion
    ".lock",
    ".min.js",
    ".min.css",
    ".map",
}

IGNORED_EXACT_FILE_NAMES: Final[set[str]] = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
}


# ---------------------------------------------------------------------------
# Hidden / temporary file rules
# ---------------------------------------------------------------------------

IGNORED_FILE_PREFIXES: Final[tuple[str, ...]] = (
    ".",
    "~",
)

IGNORED_FILE_SUFFIXES: Final[tuple[str, ...]] = (
    ".tmp",
    ".temp",
    ".swp",
    ".swo",
    ".bak",
)

ALLOWED_HIDDEN_FILE_NAMES: Final[set[str]] = {
    ".env",
}


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------

DEFAULT_HASH_ALGORITHM: Final[str] = "sha256"
DEFAULT_HASH_CHUNK_SIZE: Final[int] = 65_536


# ---------------------------------------------------------------------------
# Snapshot storage
# ---------------------------------------------------------------------------

DEFAULT_SNAPSHOT_DIR_NAME: Final[str] = ".index_snapshots"
DEFAULT_SNAPSHOT_FILE_EXTENSION: Final[str] = ".json"


# ---------------------------------------------------------------------------
# Safety / scan limits
# ---------------------------------------------------------------------------

DEFAULT_MAX_FILE_SIZE_BYTES: Final[int] = 2 * 1024 * 1024  # 2 MB


# ---------------------------------------------------------------------------
# Public exports
# ---------------------------------------------------------------------------

__all__ = [
    "UNKNOWN_LANGUAGE",
    "SUPPORTED_EXTENSIONS",
    "IGNORED_DIR_NAMES",
    "IGNORED_FILE_EXTENSIONS",
    "IGNORED_EXACT_FILE_NAMES",
    "IGNORED_FILE_PREFIXES",
    "IGNORED_FILE_SUFFIXES",
    "DEFAULT_HASH_ALGORITHM",
    "DEFAULT_HASH_CHUNK_SIZE",
    "DEFAULT_SNAPSHOT_DIR_NAME",
    "DEFAULT_SNAPSHOT_FILE_EXTENSION",
    "DEFAULT_MAX_FILE_SIZE_BYTES",
]
