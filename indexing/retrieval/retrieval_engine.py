from __future__ import annotations

import logging
import re

from indexing.storage.read_view import DEPENDENCY_EDGE_TYPES, OWNERSHIP_EDGE_TYPES, USAGE_EDGE_TYPES, IndexReadView

from .models import (
    EntityRef,
    FileContextResult,
    FunctionContextResult,
    ModuleContextResult,
    ProjectStructureResult,
    RetrievalHit,
    RetrievalRequest,
    RetrievalResult,
    TraversalPolicy,
)
from .traversal_policy import TraversalPolicyEngine

logger = logging.getLogger(__name__)


class RetrievalEngine:
    def __init__(self, read_view: IndexReadView, traversal: TraversalPolicyEngine | None = None) -> None:
        self.read_view = read_view
        self.traversal = traversal or TraversalPolicyEngine()

    def retrieve(self, request: RetrievalRequest) -> RetrievalResult:
        logger.info("Retrieval started mode=%s query=%r seeds=%s", request.mode, request.query, len(request.seed_entity_keys))
        seeds = []
        for key in request.seed_entity_keys:
            ent = self.read_view.get_entity_by_key(key)
            if ent:
                seeds.append(ent)
        if not seeds and request.query:
            seeds = self.read_view.fts_search(request.query, request.max_results)
        seed_refs = [EntityRef(e.id, e.stable_key) for e in seeds]
        expansion = self.traversal.expand(
            seed_refs,
            self.read_view,
            TraversalPolicy(request.edge_types, request.max_depth, True, request.max_results * 4),
        ) if seed_refs else None
        id_to_hit = {e.id: RetrievalHit(e, 1.0, "seed lexical/key match") for e in seeds}
        if expansion:
            for entity_id in expansion.entity_ids:
                if entity_id in id_to_hit:
                    continue
                ent = self.read_view.get_entity(entity_id)
                if ent:
                    id_to_hit[entity_id] = RetrievalHit(ent, 0.65, expansion.reasons.get(entity_id, "graph expansion"))
        hits = tuple(sorted(id_to_hit.values(), key=lambda h: (-h.score, h.entity.entity_type, h.entity.display_name))[:request.max_results])
        return RetrievalResult(request, hits, expansion.entity_ids if expansion else ())

    def get_project_structure(self, project_id: str | None = None) -> ProjectStructureResult:
        resolved_project_id = project_id or self.read_view.get_latest_project_id()
        return ProjectStructureResult(resolved_project_id, tuple(self.read_view.get_project_tree(resolved_project_id)))

    def get_module_context(
        self,
        module_object_id: str | None = None,
        query: str | None = None,
        *,
        max_depth: int = 20,
        include_inbound_usage: bool = True,
    ) -> ModuleContextResult:
        module = self._resolve_object(module_object_id, query, ("module", "directory", "file"))
        structure = tuple(self.read_view.get_owned_objects(module.id, OWNERSHIP_EDGE_TYPES, max_depth))
        object_ids = tuple(dict.fromkeys((module.id, *(obj.id for obj in structure))))
        internal_edges = tuple(self.read_view.get_edges_between(object_ids, OWNERSHIP_EDGE_TYPES + USAGE_EDGE_TYPES))
        outbound = tuple(self.read_view.get_boundary_edges(object_ids, "outbound", USAGE_EDGE_TYPES))
        inbound = tuple(self.read_view.get_boundary_edges(object_ids, "inbound", USAGE_EDGE_TYPES)) if include_inbound_usage else ()
        return ModuleContextResult(module, structure, internal_edges, outbound, inbound)

    def get_file_context(
        self,
        file_object_id: str | None = None,
        path: str | None = None,
        query: str | None = None,
        *,
        max_depth: int = 20,
        include_reverse_dependents: bool = True,
    ) -> FileContextResult:
        if file_object_id:
            file_obj = self._resolve_object(file_object_id, None, ("file",))
        elif path:
            file_obj = self.read_view.get_file_object_by_path(path)
            if file_obj is None:
                raise ValueError(f"File object not found for path: {path}")
        else:
            file_obj = self._resolve_object(None, query, ("file",))
        defined = tuple(self.read_view.get_owned_objects(file_obj.id, OWNERSHIP_EDGE_TYPES, max_depth=3))
        seed_ids = tuple(dict.fromkeys((file_obj.id, *(obj.id for obj in defined))))
        dependencies = self._dedupe_hits(
            hit
            for seed_id in seed_ids
            for hit in self.read_view.get_dependency_hits(seed_id, DEPENDENCY_EDGE_TYPES, max_depth, "outbound")
        )
        dependents = self._dedupe_hits(
            hit
            for seed_id in seed_ids
            for hit in self.read_view.get_dependency_hits(seed_id, DEPENDENCY_EDGE_TYPES, max_depth, "inbound")
        ) if include_reverse_dependents else ()
        internal_edges = tuple(self.read_view.get_edges_between(seed_ids, OWNERSHIP_EDGE_TYPES + USAGE_EDGE_TYPES))
        return FileContextResult(file_obj, defined, tuple(dependencies), tuple(dependents), internal_edges)

    def get_function_context(
        self,
        function_object_id: str | None = None,
        query: str | None = None,
        *,
        max_depth: int = 20,
        include_reverse_dependents: bool = True,
    ) -> FunctionContextResult:
        function = self._resolve_object(function_object_id, query, ("function", "method"))
        owners = tuple(self.read_view.get_owner_chain(function.id, OWNERSHIP_EDGE_TYPES, max_depth=10))
        data_shapes = self.read_view.get_function_data_shapes(function.id)
        dependencies = tuple(self.read_view.get_dependency_hits(function.id, DEPENDENCY_EDGE_TYPES, max_depth, "outbound"))
        dependents = tuple(self.read_view.get_dependency_hits(function.id, DEPENDENCY_EDGE_TYPES, max_depth, "inbound")) if include_reverse_dependents else ()
        return FunctionContextResult(function, owners, data_shapes, dependencies, dependents)

    def get_context_for_query(self, query: str, scope: str = "auto"):
        resolved = self._infer_scope(query) if scope == "auto" else scope
        resolved = self._normalize_scope(resolved)
        search_query = self._clean_scoped_query(query, resolved)

        if resolved == "project_structure":
            return self.get_project_structure()

        if resolved == "module":
            return self.get_module_context(query=search_query)

        if resolved == "file":
            normalized = search_query.replace("\\", "/").strip()
            if (
                "/" in normalized
                or any(
                    normalized.endswith(ext)
                    for ext in (".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs")
                )
            ):
                return self.get_file_context(path=normalized)
            return self.get_file_context(query=search_query)

        if resolved == "function":
            return self.get_function_context(query=search_query)

        result = self.retrieve(RetrievalRequest(query=query, max_depth=2, max_results=30))
        if result.hits:
            best = result.hits[0].entity
        else:
            best = self._find_best_object_from_query_tokens(query)
            if best is None:
                return result
        if best.entity_type in ("function", "method"):
            return self.get_function_context(function_object_id=best.id)
        if best.entity_type == "file":
            return self.get_file_context(file_object_id=best.id)
        if best.entity_type in ("module", "directory"):
            return self.get_module_context(module_object_id=best.id)

        return result

    def _normalize_scope(self, scope: str) -> str:
        normalized = scope.strip().casefold()
        aliases = {
            "project": "project_structure",
            "project_structure": "project_structure",
            "structure": "project_structure",
            "tree": "project_structure",
            "folder_tree": "project_structure",
            "file_tree": "project_structure",
            "module": "module",
            "directory": "module",
            "folder": "module",
            "file": "file",
            "function": "function",
            "method": "function",
            "auto": "auto",
            "natural_language": "natural_language",
        }
        return aliases.get(normalized, normalized)

    def _clean_scoped_query(self, query: str, scope: str) -> str:
        cleaned = query.strip()
        lowered = cleaned.casefold()
        for token in (
            "project structure",
            "project",
            "structure",
            "folder tree",
            "file tree",
            "module",
            "directory",
            "folder",
            "file",
            "function",
            "method",
        ):
            prefix = token + " "
            if lowered.startswith(prefix):
                return cleaned[len(prefix):].strip()
        return cleaned

    def _resolve_object(self, object_id: str | None, query: str | None, object_types: tuple[str, ...]):
        if object_id:
            obj = self.read_view.get_entity(object_id)
            if obj is None:
                obj = self.read_view.get_entity_by_key(object_id)
            if obj is None:
                raise ValueError(f"Object not found: {object_id}")
            return obj
        if not query:
            raise ValueError("Either object_id or query is required")
        obj = self.read_view.find_best_object(query, object_types)
        if obj is None:
            raise ValueError(f"No {object_types or 'object'} found for query: {query}")
        return obj

    def _find_best_object_from_query_tokens(self, query: str):
        stop_words = {
            "need", "modify", "understand", "dependencies", "dependency",
            "context", "change", "update", "the", "and", "for", "with",
            "this", "that", "function", "file", "module", "project",
        }
        tokens = {
            token
            for token in re.findall(r"[A-Za-z_$][\w$./-]*", query)
            if len(token) >= 3 and token.casefold() not in stop_words
        }

        for token in sorted(tokens, key=lambda value: (-len(value), value)):
            obj = self.read_view.find_best_object(
                token,
                ("function", "method", "file", "directory", "route"),
            )
            if obj is not None:
                return obj

        return None

    def _infer_scope(self, query: str) -> str:
        q = query.casefold()
        if "project structure" in q or "folder tree" in q or "file tree" in q:
            return "project_structure"
        if "module" in q or "directory" in q or "folder" in q:
            return "module"
        if "file" in q or any(ext in q for ext in (".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs")):
            return "file"
        if "function" in q or "method" in q:
            return "function"
        return "natural_language"

    def _dedupe_hits(self, hits):
        best_by_key = {}
        for hit in hits:
            key = (hit.edge.id, hit.direction)
            current = best_by_key.get(key)
            if current is None or hit.depth < current.depth:
                best_by_key[key] = hit
        return tuple(
            sorted(
                best_by_key.values(),
                key=lambda h: (h.depth, h.edge.edge_type, h.target.display_name),
            )
        )
