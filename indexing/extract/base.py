from __future__ import annotations

from abc import ABC, abstractmethod

from indexing.scanner.models import FileRecord

from .models import ExtractedFileFacts


class FileExtractor(ABC):
    @abstractmethod
    def extract(self, file_record: FileRecord, content: str) -> ExtractedFileFacts:
        raise NotImplementedError
