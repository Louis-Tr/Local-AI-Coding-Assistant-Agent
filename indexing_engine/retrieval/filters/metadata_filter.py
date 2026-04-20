"""Candidate metadata filtering."""

from __future__ import annotations

from ..models import RetrievalCandidate, RetrievalQuery


class MetadataFilter:
    def filter(
        self, candidates: list[RetrievalCandidate], query: RetrievalQuery
    ) -> list[RetrievalCandidate]:
        if not query.filters:
            return candidates

        result: list[RetrievalCandidate] = []
        for candidate in candidates:
            metadata = candidate.metadata or {}
            if (
                "language" in query.filters
                and metadata.get("language") != query.filters["language"]
            ):
                continue
            if (
                "symbol_kind" in query.filters
                and metadata.get("symbol_kind") != query.filters["symbol_kind"]
            ):
                continue
            if "path_prefix" in query.filters and not candidate.file_path.startswith(
                query.filters["path_prefix"]
            ):
                continue
            if "changed_only" in query.filters and query.filters["changed_only"]:
                if not metadata.get("changed", False):
                    continue
            result.append(candidate)
        return result
