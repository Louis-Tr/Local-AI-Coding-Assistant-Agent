"""Apply code-aware reranking boosts and diversity control."""

from __future__ import annotations

from pathlib import Path

from ..models import RetrievalCandidate, RetrievalQuery


class Reranker:
    def rerank(
        self,
        candidates: list[RetrievalCandidate],
        query: RetrievalQuery,
        top_k: int,
    ) -> list[RetrievalCandidate]:
        query_text = str(query.normalized_text or "").casefold()
        keywords = {
            str(keyword).casefold()
            for keyword in query.keywords
            if str(keyword).strip()
        }
        intent = self._infer_intent(query_text, keywords)

        for candidate in candidates:
            candidate.final_score += self._boost_exact_symbol_match(
                candidate, query_text
            )
            candidate.final_score += self._boost_path_match(
                candidate, query_text, keywords
            )
            candidate.final_score += self._boost_signature_match(candidate, keywords)
            candidate.final_score += self._boost_artifact_match(
                candidate, query_text, keywords, intent
            )
            candidate.final_score += self._penalize_generic_mismatch(candidate, intent)
            candidate.final_score += self._penalize_cross_domain_mismatch(
                candidate, intent
            )

        candidates.sort(key=lambda item: item.final_score, reverse=True)
        return self._apply_diversity_limit(candidates, top_k=top_k)

    def _boost_exact_symbol_match(
        self,
        candidate: RetrievalCandidate,
        query_text: str,
    ) -> float:
        symbol_name = str(candidate.metadata.get("symbol_name", "")).strip().casefold()
        if not symbol_name:
            return 0.0
        return 0.28 if symbol_name in query_text else 0.0

    def _boost_path_match(
        self,
        candidate: RetrievalCandidate,
        query_text: str,
        keywords: set[str],
    ) -> float:
        file_path = self._normalize_path(candidate.file_path)
        if not file_path:
            return 0.0

        score = 0.0
        if file_path in query_text:
            score += 0.22

        path_parts = [part for part in file_path.split("/") if part]
        overlap = sum(1 for part in path_parts if part in keywords)
        score += min(overlap * 0.04, 0.20)

        file_stem = Path(file_path).stem.casefold()
        if file_stem and file_stem in keywords:
            score += 0.10

        return score

    def _boost_signature_match(
        self,
        candidate: RetrievalCandidate,
        keywords: set[str],
    ) -> float:
        signature = str(candidate.metadata.get("signature", "")).casefold()
        if not signature:
            return 0.0

        overlap = sum(1 for keyword in keywords if keyword and keyword in signature)
        return min(overlap * 0.05, 0.18)

    def _boost_artifact_match(
        self,
        candidate: RetrievalCandidate,
        query_text: str,
        keywords: set[str],
        intent: str,
    ) -> float:
        file_path = self._normalize_path(candidate.file_path)
        text = str(candidate.text or "").casefold()
        haystack = f"{file_path} {text}"

        score = 0.0

        if intent == "api_route":
            if "apps/api/src" in file_path:
                score += 0.18
            if any(
                token in haystack
                for token in ("route", "router", "controller", "handler", "service")
            ):
                score += 0.22
            if any(
                token in keywords
                for token in (
                    "get",
                    "post",
                    "endpoint",
                    "query",
                    "validation",
                    "response",
                )
            ):
                score += 0.06

        elif intent == "ui_component":
            if any(
                token in file_path
                for token in (
                    "apps/web/src",
                    "/components/",
                    "/pages/",
                    "/screens/",
                    "/hooks/",
                )
            ):
                score += 0.18
            if any(
                token in haystack for token in ("component", "page", "screen", "hook")
            ):
                score += 0.20

        elif intent == "database_change":
            if any(
                token in file_path
                for token in (
                    "/db/",
                    "/database/",
                    "/migrations/",
                    "/schema",
                    "/models/",
                )
            ):
                score += 0.22
            if any(
                token in haystack
                for token in ("migration", "schema", "sql", "model", "repository")
            ):
                score += 0.16

        return score

    def _penalize_generic_mismatch(
        self,
        candidate: RetrievalCandidate,
        intent: str,
    ) -> float:
        file_path = self._normalize_path(candidate.file_path)
        file_name = Path(file_path).name

        if file_name in {
            "package.json",
            "tsconfig.json",
            "tsconfig.base.json",
            "readme.md",
            "pnpm-lock.yaml",
            "package-lock.json",
            "yarn.lock",
        }:
            if intent in {"api_route", "ui_component", "database_change"}:
                return -0.95
            return -0.45

        return 0.0

    def _penalize_cross_domain_mismatch(
        self,
        candidate: RetrievalCandidate,
        intent: str,
    ) -> float:
        file_path = self._normalize_path(candidate.file_path)

        if intent == "api_route":
            if "apps/web/src" in file_path:
                return -0.40
            if "middleware" in file_path:
                return -0.08

        if intent == "ui_component" and "apps/api/src" in file_path:
            return -0.40

        return 0.0

    def _apply_diversity_limit(
        self,
        candidates: list[RetrievalCandidate],
        top_k: int,
    ) -> list[RetrievalCandidate]:
        selected: list[RetrievalCandidate] = []
        per_file_count: dict[str, int] = {}

        for candidate in candidates:
            file_path = self._normalize_path(candidate.file_path) or "__unknown__"
            used = per_file_count.get(file_path, 0)
            if used >= 2:
                continue
            selected.append(candidate)
            per_file_count[file_path] = used + 1
            if len(selected) >= top_k:
                break

        return selected

    def _infer_intent(self, query_text: str, keywords: set[str]) -> str:
        if any(
            token in query_text
            for token in (
                " route",
                "router",
                "controller",
                "handler",
                "endpoint",
                "query param",
                "validation",
                "json response",
                "/",
                "backend/api",
                "api",
            )
        ) or any(
            token in keywords
            for token in (
                "get",
                "post",
                "put",
                "patch",
                "delete",
                "route",
                "router",
                "controller",
                "handler",
                "endpoint",
            )
        ):
            return "api_route"

        if any(
            token in query_text
            for token in (
                "component",
                "page",
                "screen",
                "hook",
                "frontend",
                "ui",
                "web",
            )
        ):
            return "ui_component"

        if any(
            token in query_text
            for token in ("migration", "schema", "database", "db", "sql", "model")
        ):
            return "database_change"

        return "generic_code"

    def _normalize_path(self, value: str | None) -> str:
        return str(value or "").replace("\\", "/").strip().casefold()
