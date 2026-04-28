from __future__ import annotations

import logging
from typing import Iterable

from indexing.retrieval.models import (
    FileContextResult,
    FunctionContextResult,
    ModuleContextResult,
    ProjectStructureResult,
    RetrievalResult,
)
from indexing.storage.models import DependencyHitView, EdgeView, EntityView, TreeNodeView
from indexing.storage.read_view import IndexReadView

from .models import AssembledContext, ContextBudget, ContextItem

logger = logging.getLogger(__name__)


class ContextAssembler:
    """Assembly layer: converts deterministic retrieval results to agent-ready context."""

    def assemble(self, retrieval_result: RetrievalResult, read_view: IndexReadView, budget: ContextBudget) -> AssembledContext:
        logger.info("Context assembly started hits=%s budget_items=%s budget_chars=%s", len(retrieval_result.hits), budget.max_items, budget.max_chars)
        items: list[ContextItem] = []
        chunks: list[str] = []
        used_chars = 0
        seen = set()
        for hit in retrieval_result.hits:
            e = hit.entity
            key = (e.id, e.file_path, e.start_line, e.end_line)
            if key in seen:
                continue
            seen.add(key)
            item = ContextItem(e.id, e.stable_key, e.entity_type, e.display_name, e.file_path, e.start_line, e.end_line, hit.reason, hit.score)
            chunk = self._object_chunk(e, reason=hit.reason, score=hit.score)
            if used_chars + len(chunk) > budget.max_chars:
                break
            items.append(item)
            chunks.append(chunk)
            used_chars += len(chunk)
            if len(items) >= budget.max_items:
                break
        text = "# Retrieved deterministic context\n" + "\n".join(chunks)
        return AssembledContext(tuple(items), text, retrieval_result.warnings)

    def assemble_project_structure(self, result: ProjectStructureResult, budget: ContextBudget) -> AssembledContext:
        chunks = ["# Project structure", f"project_id: {result.project_id or 'unknown'}", ""]
        for node in result.nodes[: budget.max_items]:
            depth = 0 if node.canonical_key == "." else node.canonical_key.count("/") + 1
            indent = "  " * max(depth - 1, 0)
            suffix = "/" if node.node_type == "directory" else ""
            chunks.append(f"{indent}- {node.name}{suffix} ({node.canonical_key})")
        text = self._fit("\n".join(chunks), budget)
        return AssembledContext((), text, ())

    def assemble_module_context(self, result: ModuleContextResult, budget: ContextBudget) -> AssembledContext:
        chunks = ["# Module context", self._object_chunk(result.module, reason="module seed", score=1.0)]
        chunks.append("## Structure")
        chunks.extend(self._object_lines(result.structure, limit=budget.max_items))
        chunks.append("## Internal edges")
        chunks.extend(self._edge_lines(result.internal_edges, limit=budget.max_items))
        chunks.append("## Outbound dependencies")
        chunks.extend(self._dependency_lines(result.outbound_dependencies, limit=budget.max_items))
        chunks.append("## Inbound usage")
        chunks.extend(self._dependency_lines(result.inbound_usages, limit=budget.max_items))
        items = tuple(self._context_items([result.module, *result.structure], "module context"))
        return AssembledContext(items[: budget.max_items], self._fit("\n".join(chunks), budget), ())

    def assemble_file_context(self, result: FileContextResult, budget: ContextBudget) -> AssembledContext:
        chunks = ["# File context", self._object_chunk(result.file, reason="file seed", score=1.0)]
        chunks.append("## Defined objects")
        chunks.extend(self._object_lines(result.defined_objects, limit=budget.max_items))
        chunks.append("## Internal edges")
        chunks.extend(self._edge_lines(result.internal_edges, limit=budget.max_items))
        chunks.append("## Dependencies")
        chunks.extend(self._dependency_lines(result.dependencies, limit=budget.max_items))
        chunks.append("## Dependents / impact")
        chunks.extend(self._dependency_lines(result.dependents, limit=budget.max_items))
        items = tuple(self._context_items([result.file, *result.defined_objects], "file context"))
        return AssembledContext(items[: budget.max_items], self._fit("\n".join(chunks), budget), ())

    def assemble_function_context(self, result: FunctionContextResult, budget: ContextBudget) -> AssembledContext:
        chunks = ["# Function context", self._object_chunk(result.function, reason="function seed", score=1.0)]
        chunks.append("## Owners")
        chunks.extend(self._object_lines(result.owners, limit=budget.max_items))
        chunks.append("## Data shapes")
        chunks.append(f"- input_raw: {result.data_shapes.get('input_raw')}")
        chunks.append(f"- output_raw: {result.data_shapes.get('output_raw')}")
        input_schema = result.data_shapes.get("input_schema")
        output_schema = result.data_shapes.get("output_schema")
        if isinstance(input_schema, EntityView):
            chunks.append(f"- input_schema: {input_schema.display_name} ({input_schema.stable_key})")
        if isinstance(output_schema, EntityView):
            chunks.append(f"- output_schema: {output_schema.display_name} ({output_schema.stable_key})")
        chunks.append("## Dependencies")
        chunks.extend(self._dependency_lines(result.dependencies, limit=budget.max_items))
        chunks.append("## Dependents / impact")
        chunks.extend(self._dependency_lines(result.dependents, limit=budget.max_items))
        items = tuple(self._context_items([result.function, *result.owners], "function context"))
        return AssembledContext(items[: budget.max_items], self._fit("\n".join(chunks), budget), ())

    def ask(self, question: str, retrieval_engine, budget: ContextBudget | None = None, scope: str = "auto") -> AssembledContext:
        """Agent-facing entry point: ask in plain text and receive deterministic context."""
        budget = budget or ContextBudget()
        result = retrieval_engine.get_context_for_query(question, scope=scope)
        if isinstance(result, ProjectStructureResult):
            return self.assemble_project_structure(result, budget)
        if isinstance(result, ModuleContextResult):
            return self.assemble_module_context(result, budget)
        if isinstance(result, FileContextResult):
            return self.assemble_file_context(result, budget)
        if isinstance(result, FunctionContextResult):
            return self.assemble_function_context(result, budget)
        if isinstance(result, RetrievalResult):
            return self.assemble(result, retrieval_engine.read_view, budget)
        raise TypeError(f"Unsupported context result: {type(result)!r}")

    def _object_chunk(self, e: EntityView, *, reason: str, score: float) -> str:
        line_ref = f"{e.file_path}:{e.start_line}-{e.end_line}" if e.file_path and e.start_line else (e.file_path or "no-file")
        return f"- [{e.entity_type}] {e.display_name}\n  key: {e.stable_key}\n  location: {line_ref}\n  reason: {reason}\n  score: {score:.2f}\n"

    def _object_lines(self, objects: Iterable[EntityView], *, limit: int) -> list[str]:
        lines = []
        for obj in list(objects)[:limit]:
            loc = f"{obj.file_path}:{obj.start_line}-{obj.end_line}" if obj.file_path and obj.start_line else (obj.file_path or "no-file")
            lines.append(f"- [{obj.entity_type}] {obj.display_name} | {loc} | {obj.stable_key}")
        return lines or ["- none"]

    def _edge_lines(self, edges: Iterable[EdgeView], *, limit: int) -> list[str]:
        lines = []
        for edge in list(edges)[:limit]:
            lines.append(f"- {edge.from_entity_id} --{edge.edge_type}--> {edge.to_entity_id} ({edge.evidence_ref})")
        return lines or ["- none"]

    def _dependency_lines(self, hits: Iterable[DependencyHitView], *, limit: int) -> list[str]:
        lines = []
        for hit in list(hits)[:limit]:
            lines.append(
                f"- depth={hit.depth} [{hit.edge.edge_type}] "
                f"{hit.source.entity_type}:{hit.source.display_name} -> "
                f"{hit.target.entity_type}:{hit.target.display_name}"
            )
        return lines or ["- none"]

    def _context_items(self, objects: Iterable[EntityView], reason: str) -> list[ContextItem]:
        return [ContextItem(o.id, o.stable_key, o.entity_type, o.display_name, o.file_path, o.start_line, o.end_line, reason, 1.0) for o in objects]

    def _fit(self, text: str, budget: ContextBudget) -> str:
        if len(text) <= budget.max_chars:
            return text
        return text[: budget.max_chars] + "\n...[truncated by context budget]"
