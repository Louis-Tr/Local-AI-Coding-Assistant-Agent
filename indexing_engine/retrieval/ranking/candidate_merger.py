"""Merge candidates from different sources with stronger semantic dedupe."""

from __future__ import annotations

import re
from typing import Iterable

from ..models import RetrievalCandidate


class CandidateMerger:
    def merge(
        self,
        lexical: list[RetrievalCandidate],
        vector: list[RetrievalCandidate],
        summary: list[RetrievalCandidate],
        graph: list[RetrievalCandidate],
    ) -> list[RetrievalCandidate]:
        merged: dict[str, RetrievalCandidate] = {}

        for candidate in self._iter_all(lexical, vector, summary, graph):
            key = self._build_merge_key(candidate)
            existing = merged.get(key)
            if existing is None:
                merged[key] = candidate
                self._mark_candidate_source(candidate)
                continue

            self._merge_candidate(existing, candidate)

        return list(merged.values())

    def _iter_all(
        self,
        lexical: list[RetrievalCandidate],
        vector: list[RetrievalCandidate],
        summary: list[RetrievalCandidate],
        graph: list[RetrievalCandidate],
    ) -> Iterable[RetrievalCandidate]:
        yield from lexical
        yield from vector
        yield from summary
        yield from graph

    def _build_merge_key(self, candidate: RetrievalCandidate) -> str:
        file_path = self._normalize_path(candidate.file_path)
        symbol_id = str(candidate.symbol_id or "").strip()
        symbol_name = str(candidate.metadata.get("symbol_name", "")).strip()
        chunk_type = (
            str(candidate.metadata.get("chunk_type", "")).strip()
            or str(getattr(candidate, "chunk_type", "")).strip()
        )
        source_type = str(candidate.source_type or "").strip()

        if symbol_id:
            return f"{file_path}::symbol_id::{symbol_id}"

        if symbol_name:
            return f"{file_path}::symbol_name::{symbol_name.casefold()}"

        text_fingerprint = self._text_fingerprint(candidate.text)
        if text_fingerprint:
            return (
                f"{file_path}::chunk::{chunk_type or source_type}::{text_fingerprint}"
            )

        if candidate.id:
            return str(candidate.id)

        return f"{file_path}::{chunk_type or source_type or 'candidate'}"

    def _merge_candidate(
        self,
        existing: RetrievalCandidate,
        incoming: RetrievalCandidate,
    ) -> None:
        existing.lexical_score = max(existing.lexical_score, incoming.lexical_score)
        existing.vector_score = max(existing.vector_score, incoming.vector_score)
        existing.summary_score = max(existing.summary_score, incoming.summary_score)
        existing.graph_score = max(existing.graph_score, incoming.graph_score)
        existing.final_score = max(existing.final_score, incoming.final_score)

        for reason in incoming.reasons:
            if reason not in existing.reasons:
                existing.reasons.append(reason)

        for key, value in incoming.metadata.items():
            existing.metadata.setdefault(key, value)

        self._mark_candidate_source(existing)
        self._merge_source_markers(existing, incoming)

        if len(incoming.text) > len(existing.text):
            existing.text = incoming.text

    def _mark_candidate_source(self, candidate: RetrievalCandidate) -> None:
        source_markers = candidate.metadata.setdefault("merged_sources", [])
        source_name = str(candidate.source_type or "").strip()
        if source_name and source_name not in source_markers:
            source_markers.append(source_name)

    def _merge_source_markers(
        self,
        existing: RetrievalCandidate,
        incoming: RetrievalCandidate,
    ) -> None:
        existing_sources = existing.metadata.setdefault("merged_sources", [])
        incoming_sources = incoming.metadata.get("merged_sources", [])
        if isinstance(incoming_sources, list):
            for source_name in incoming_sources:
                if source_name not in existing_sources:
                    existing_sources.append(source_name)

        incoming_source_name = str(incoming.source_type or "").strip()
        if incoming_source_name and incoming_source_name not in existing_sources:
            existing_sources.append(incoming_source_name)

    def _normalize_path(self, value: str | None) -> str:
        return str(value or "").replace("\\", "/").strip().casefold()

    def _text_fingerprint(self, text: str | None, limit: int = 120) -> str:
        normalized = re.sub(r"\s+", " ", str(text or "").strip()).casefold()
        return normalized[:limit]
