"""Query normalization."""

from __future__ import annotations

import re


class QueryNormalizer:
    def normalize(self, text: str) -> str:
        """
        Normalize raw query text for retrieval.

        V1 behavior:
        - trim leading/trailing whitespace
        - collapse repeated internal whitespace
        - preserve original casing

        Args:
            text:
                Raw query text.

        Returns:
            Normalized query string.
        """
        return re.sub(r"\s+", " ", text).strip()
