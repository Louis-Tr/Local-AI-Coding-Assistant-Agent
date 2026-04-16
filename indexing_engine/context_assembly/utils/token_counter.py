from __future__ import annotations


class TokenCounter:
    def count(self, text: str) -> int:
        return max(1, len(text.split()))
