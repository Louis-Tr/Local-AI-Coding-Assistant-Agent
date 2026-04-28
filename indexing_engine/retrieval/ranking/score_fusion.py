"""Fuse scores across retrieval sources with code-aware priors."""

from __future__ import annotations

from pathlib import Path

from ..models import RetrievalCandidate


class ScoreFusion:
    def fuse(
        self,
        candidates: list[RetrievalCandidate],
        config,
    ) -> list[RetrievalCandidate]:
        for candidate in candidates:
            weighted_score = (
                candidate.lexical_score * config.lexical_weight
                + candidate.vector_score * config.vector_weight
                + candidate.summary_score * config.summary_weight
                + candidate.graph_score * config.graph_weight
            )

            metadata_boost = 0.0
            if candidate.metadata.get("exact_match"):
                metadata_boost += 0.08
            if candidate.metadata.get("symbol_name"):
                metadata_boost += 0.03
            if candidate.metadata.get("signature"):
                metadata_boost += 0.02

            path_prior = self._path_prior(candidate)
            reason_prior = self._reason_prior(candidate)

            candidate.final_score = (
                weighted_score + metadata_boost + path_prior + reason_prior
            )

        return candidates

    def _path_prior(self, candidate: RetrievalCandidate) -> float:
        file_path = self._normalize_path(candidate.file_path)
        file_name = Path(file_path).name

        score = 0.0

        # Strong generic-file penalties.
        if file_name in {
            "package.json",
            "tsconfig.json",
            "tsconfig.base.json",
            "readme.md",
            "pnpm-lock.yaml",
            "package-lock.json",
            "yarn.lock",
        }:
            score -= 0.70

        # Mild source-code priors.
        if any(segment in file_path for segment in ("/src/", "src/")):
            score += 0.08

        # Backend/API priors.
        if "apps/api/src" in file_path:
            score += 0.14

        if any(
            segment in file_path
            for segment in (
                "/routes/",
                "/route",
                "/router",
                "/controllers/",
                "/controller",
                "/handlers/",
                "/handler",
                "/services/",
                "/service",
            )
        ):
            score += 0.14

        # Test priors.
        if any(
            segment in file_path for segment in ("/test", "/tests/", ".spec.", ".test.")
        ):
            score += 0.06

        # Config-only files should not dominate implementation retrieval.
        if any(segment in file_path for segment in ("/config/", "/configs/")):
            score -= 0.06

        # Middleware is relevant but usually not first-choice for route creation.
        if any(segment in file_path for segment in ("/middleware/", "requestcontext")):
            score -= 0.03

        return score

    def _reason_prior(self, candidate: RetrievalCandidate) -> float:
        score = 0.0
        reasons = [str(reason).casefold() for reason in candidate.reasons]
        if "lexical match" in reasons:
            score += 0.04
        if "semantic match" in reasons:
            score += 0.02
        return score

    def _normalize_path(self, value: str | None) -> str:
        return str(value or "").replace("\\", "/").strip().casefold()
