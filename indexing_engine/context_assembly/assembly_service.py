from __future__ import annotations

from typing import Any

from .assembly_config import AssemblyConfig
from .builders.context_bundle_builder import ContextBundleBuilder
from .builders.prompt_context_builder import PromptContextBuilder
from .models import (
    AssemblyQuery,
    ContextAssemblyResult,
    ContextAssemblyStats,
)
from .organizers.dependency_organizer import DependencyOrganizer
from .organizers.section_organizer import SectionOrganizer
from .packers.chunk_packer import ChunkPacker
from .packers.section_packer import SectionPacker
from .planners.budget_planner import BudgetPlanner
from .planners.context_planner import ContextPlanner
from .reducers.context_compressor import ContextCompressor
from .reducers.deduplicator import Deduplicator
from .reducers.overlap_reducer import OverlapReducer
from .selectors.neighbor_selector import NeighborSelector
from .selectors.primary_selector import PrimarySelector
from .selectors.summary_selector import SummarySelector


class AssemblyService:
    def __init__(
        self,
        config: AssemblyConfig | None = None,
        context_planner: ContextPlanner | None = None,
        budget_planner: BudgetPlanner | None = None,
        primary_selector: PrimarySelector | None = None,
        neighbor_selector: NeighborSelector | None = None,
        summary_selector: SummarySelector | None = None,
        deduplicator: Deduplicator | None = None,
        overlap_reducer: OverlapReducer | None = None,
        context_compressor: ContextCompressor | None = None,
        dependency_organizer: DependencyOrganizer | None = None,
        section_organizer: SectionOrganizer | None = None,
        chunk_packer: ChunkPacker | None = None,
        section_packer: SectionPacker | None = None,
        bundle_builder: ContextBundleBuilder | None = None,
        prompt_context_builder: PromptContextBuilder | None = None,
    ) -> None:
        self._config = config or AssemblyConfig()
        self._context_planner = context_planner or ContextPlanner()
        self._budget_planner = budget_planner or BudgetPlanner()
        self._primary_selector = primary_selector or PrimarySelector()
        self._neighbor_selector = neighbor_selector or NeighborSelector()
        self._summary_selector = summary_selector or SummarySelector()
        self._deduplicator = deduplicator or Deduplicator()
        self._overlap_reducer = overlap_reducer or OverlapReducer()
        self._context_compressor = context_compressor or ContextCompressor(
            truncate_strategy=self._config.truncate_strategy
        )
        self._dependency_organizer = dependency_organizer or DependencyOrganizer()
        self._section_organizer = section_organizer or SectionOrganizer(
            priorities=self._config.section_priorities
        )
        self._chunk_packer = chunk_packer or ChunkPacker()
        self._section_packer = section_packer or SectionPacker()
        self._bundle_builder = bundle_builder or ContextBundleBuilder()
        self._prompt_context_builder = prompt_context_builder or PromptContextBuilder()

    def assemble(
        self, retrieval_result, raw_query: str, intent: str
    ) -> ContextAssemblyResult:
        query = AssemblyQuery(
            raw_query=raw_query,
            intent=intent,
            target_token_budget=self._config.max_total_tokens,
            max_chunks=self._config.max_total_chunks,
        )

        assembly_plan = self._context_planner.plan(retrieval_result)
        budget_plan = self._budget_planner.plan(query, assembly_plan)

        primary_items = self._primary_selector.select(retrieval_result, budget_plan)
        neighbor_items = self._neighbor_selector.select(retrieval_result, budget_plan)
        summary_items = self._summary_selector.select(retrieval_result, budget_plan)

        original_count = len(primary_items) + len(neighbor_items) + len(summary_items)

        all_items = primary_items + neighbor_items + summary_items
        all_items = self._deduplicator.deduplicate(all_items)
        all_items = self._overlap_reducer.reduce(all_items)
        all_items = self._context_compressor.compress(all_items, budget_plan)

        kept_by_id = {item.id for item in all_items}
        primary_items = [item for item in primary_items if item.id in kept_by_id]
        neighbor_items = [item for item in neighbor_items if item.id in kept_by_id]
        summary_items = [item for item in summary_items if item.id in kept_by_id]

        organized_neighbors = self._dependency_organizer.organize(
            primary_items, neighbor_items
        )
        sections = self._section_organizer.organize(
            primary_items, organized_neighbors, summary_items
        )

        packed_primary = self._chunk_packer.pack(primary_items)
        packed_neighbors = self._chunk_packer.pack(organized_neighbors)
        packed_summaries = self._chunk_packer.pack(summary_items)
        packed_sections = self._section_packer.pack(sections)

        bundle = self._bundle_builder.build(
            query=query,
            intent=intent,
            primary=packed_primary,
            neighbors=packed_neighbors,
            summaries=packed_summaries,
            sections=packed_sections,
        )
        prompt_context = self._prompt_context_builder.build(bundle)

        selected_count = (
            len(bundle.primary_items)
            + len(bundle.neighbor_items)
            + len(bundle.summary_items)
        )
        stats = ContextAssemblyStats(
            input_candidates=len(getattr(retrieval_result, "candidates", [])),
            selected_items=selected_count,
            dropped_items=max(0, original_count - selected_count),
            total_tokens=bundle.total_tokens,
        )

        return ContextAssemblyResult(
            bundle=bundle,
            prompt_context=prompt_context,
            stats=stats,
        )

    def assemble_from_candidates(
        self,
        *,
        retrieval_result: Any,
        selected_candidates: list[Any],
        raw_query: str,
        intent: str,
    ):
        """
        Assemble context from an explicit candidate subset instead of
        re-running full retrieval selection.

        Strategy:
        - clone the retrieval result shape
        - replace candidates with the selected subset
        - reuse the normal assemble pipeline
        """
        filtered_result = self._clone_retrieval_result_with_candidates(
            retrieval_result=retrieval_result,
            candidates=selected_candidates,
        )

        return self.assemble(
            retrieval_result=filtered_result,
            raw_query=raw_query,
            intent=intent,
        )

    def _clone_retrieval_result_with_candidates(
        self,
        *,
        retrieval_result: Any,
        candidates: list[Any],
    ):
        """
        Best-effort shallow clone of RetrievalResult while replacing candidates.

        This assumes your RetrievalResult constructor accepts:
        - query
        - intent
        - candidates
        - stats
        """
        result_type = type(retrieval_result)

        stats = getattr(retrieval_result, "stats", None)
        if stats is not None:
            stats_type = type(stats)
            stats = stats_type(
                lexical_hits=getattr(stats, "lexical_hits", 0),
                vector_hits=getattr(stats, "vector_hits", 0),
                summary_hits=getattr(stats, "summary_hits", 0),
                graph_expanded=getattr(stats, "graph_expanded", 0),
                returned=len(candidates),
            )

        return result_type(
            query=getattr(retrieval_result, "query"),
            intent=getattr(retrieval_result, "intent"),
            candidates=candidates,
            stats=stats,
        )
