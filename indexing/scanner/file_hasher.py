from __future__ import annotations

import hashlib
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class FileHasher:
    def __init__(self, algorithm: str = "sha256", chunk_size: int = 1024 * 1024) -> None:
        self.algorithm = algorithm
        self.chunk_size = chunk_size

    def hash_file(self, path: Path) -> str:
        logger.debug("Hashing file path=%s algorithm=%s", path, self.algorithm)
        hasher = hashlib.new(self.algorithm)
        with path.open("rb") as file_obj:
            while True:
                chunk = file_obj.read(self.chunk_size)
                if not chunk:
                    break
                hasher.update(chunk)
        return hasher.hexdigest()
