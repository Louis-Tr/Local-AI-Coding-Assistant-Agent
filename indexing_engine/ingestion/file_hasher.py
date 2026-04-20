"""
File hasher for the ingestion layer.

This module provides deterministic content hashing for repository files.

Responsibilities:
- hash file contents, not metadata
- read files in chunks for memory efficiency
- return stable hexadecimal digests

Non-responsibilities:
- file filtering
- repo scanning
- language detection
- snapshot persistence
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .constants import DEFAULT_HASH_ALGORITHM, DEFAULT_HASH_CHUNK_SIZE
from .interfaces import FileHasherProtocol


class FileHasher(FileHasherProtocol):
    """
    Default file content hasher for ingestion V1.

    Files are read in fixed-size chunks so hashing remains memory-efficient
    even for larger supported files.
    """

    def __init__(
        self,
        algorithm: str = DEFAULT_HASH_ALGORITHM,
        chunk_size: int = DEFAULT_HASH_CHUNK_SIZE,
    ) -> None:
        """
        Initialize the file hasher.

        Args:
            algorithm:
                Name of the hashlib algorithm to use.
                Example: "sha256"

            chunk_size:
                Number of bytes to read per chunk while hashing.
                Must be greater than 0.
        """
        if not algorithm:
            raise ValueError("algorithm must be a non-empty string")

        if chunk_size <= 0:
            raise ValueError("chunk_size must be greater than 0")

        self._algorithm = algorithm
        self._chunk_size = chunk_size

        try:
            hashlib.new(self._algorithm)
        except ValueError as exc:
            raise ValueError(f"unsupported hash algorithm: {algorithm}") from exc

    @property
    def algorithm(self) -> str:
        """
        Return the configured hash algorithm name.
        """
        return self._algorithm

    @property
    def chunk_size(self) -> int:
        """
        Return the configured chunk size in bytes.
        """
        return self._chunk_size

    def hash_file(self, path: Path) -> str:
        """
        Compute and return a stable hexadecimal content hash for the file.

        Args:
            path:
                File path to hash.

        Returns:
            Hexadecimal digest string for the file contents.

        Raises:
            FileNotFoundError:
                If the file does not exist.

            IsADirectoryError:
                If the path points to a directory.

            OSError:
                If the file cannot be read.
        """
        if not path.exists():
            raise FileNotFoundError(f"file does not exist: {path}")

        if path.is_dir():
            raise IsADirectoryError(f"expected a file but got directory: {path}")

        digest = hashlib.new(self._algorithm)

        with path.open("rb") as file_obj:
            while chunk := file_obj.read(self._chunk_size):
                digest.update(chunk)

        return digest.hexdigest()


__all__ = ["FileHasher"]
