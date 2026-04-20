"""
Language detector for the ingestion layer.

This module maps file paths to normalized language names.

Responsibilities:
- detect language from file name / extension
- tell whether a file is supported by ingestion
- normalize extension lookup in one place

Non-responsibilities:
- file filtering
- hashing
- repo scanning
- AST parsing
"""

from __future__ import annotations

from pathlib import Path

from .constants import SUPPORTED_EXTENSIONS, UNKNOWN_LANGUAGE
from .interfaces import LanguageDetectorProtocol


class LanguageDetector(LanguageDetectorProtocol):
    """
    Default language detector for ingestion V1.

    Detection is intentionally simple and deterministic:
    - match exact file name first for special files like '.env'
    - otherwise match the full lowercase suffix chain when useful
    - otherwise match the last lowercase suffix
    - fallback to 'unknown'
    """

    def __init__(self, extension_map: dict[str, str] | None = None) -> None:
        """
        Initialize the detector.

        Args:
            extension_map:
                Optional override mapping from extension-like key to normalized
                language name.

        Notes:
            Keys should be lowercase. Examples:
            - ".py" -> "python"
            - ".tsx" -> "typescript"
            - ".env" -> "dotenv"
        """
        self._extension_map = {
            key.casefold(): value
            for key, value in (extension_map or SUPPORTED_EXTENSIONS).items()
        }

    def detect(self, path: Path) -> str:
        """
        Detect and return the normalized language for the given file path.

        Detection order:
        1. Exact full file name match, useful for files like '.env'
        2. Full suffix chain match, useful for compound cases if configured
        3. Last suffix match, the normal case
        4. Fallback to 'unknown'

        Args:
            path:
                File path to inspect.

        Returns:
            A normalized language string such as:
            'python', 'typescript', 'javascript', 'json', or 'unknown'.
        """
        file_name = path.name.casefold()

        exact_name_match = self._extension_map.get(file_name)
        if exact_name_match is not None:
            return exact_name_match

        suffixes = [suffix.casefold() for suffix in path.suffixes]
        if suffixes:
            full_suffix = "".join(suffixes)
            full_suffix_match = self._extension_map.get(full_suffix)
            if full_suffix_match is not None:
                return full_suffix_match

            last_suffix = suffixes[-1]
            last_suffix_match = self._extension_map.get(last_suffix)
            if last_suffix_match is not None:
                return last_suffix_match

        return UNKNOWN_LANGUAGE

    def is_supported(self, path: Path) -> bool:
        """
        Return True if the file is supported by the ingestion layer.

        Args:
            path:
                File path to inspect.

        Returns:
            True if the detector resolves the file to a known language,
            otherwise False.
        """
        return self.detect(path) != UNKNOWN_LANGUAGE


__all__ = ["LanguageDetector"]
