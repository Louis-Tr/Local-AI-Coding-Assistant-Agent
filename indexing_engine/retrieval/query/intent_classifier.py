"""Rule-based intent classifier."""

from __future__ import annotations

from ..models import QueryIntent, RetrievalQuery


class IntentClassifier:
    def classify(self, query: RetrievalQuery) -> QueryIntent:
        text = query.normalized_text

        if any(
            token in text
            for token in ["error", "bug", "traceback", "exception", "fail"]
        ):
            return QueryIntent(name="bug_trace", confidence=0.85)
        if any(token in text for token in ["refactor", "rename", "cleanup"]):
            return QueryIntent(name="refactor", confidence=0.80)
        if any(
            token in text for token in ["architecture", "flow", "module", "how does"]
        ):
            return QueryIntent(name="architecture", confidence=0.78)
        if any(token in text for token in ["test", "spec", "assert"]):
            return QueryIntent(name="test_related", confidence=0.76)
        if "/" in query.raw_text or ".py" in text or ".ts" in text or ".js" in text:
            return QueryIntent(name="file_lookup", confidence=0.75)
        if (
            query.raw_text.strip()
            and query.raw_text.strip() == query.raw_text.strip().split()[-1]
            and any(ch.isupper() for ch in query.raw_text)
        ):
            return QueryIntent(name="symbol_lookup", confidence=0.70)
        return QueryIntent(name="implementation", confidence=0.65)
