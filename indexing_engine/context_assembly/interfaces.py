from __future__ import annotations

from typing import Protocol, runtime_checkable

from .models import (
    AssemblyPlan,
    AssemblyQuery,
    BudgetPlan,
    ContextBundle,
    ContextItem,
    ContextSection,
    ContextAssemblyResult,
    PromptContext,
)


@runtime_checkable
class ContextPlannerProtocol(Protocol):
    def plan(self, retrieval_result) -> AssemblyPlan: ...


@runtime_checkable
class BudgetPlannerProtocol(Protocol):
    def plan(self, query: AssemblyQuery, assembly_plan: AssemblyPlan) -> BudgetPlan: ...


@runtime_checkable
class PrimarySelectorProtocol(Protocol):
    def select(
        self, retrieval_result, budget_plan: BudgetPlan
    ) -> list[ContextItem]: ...


@runtime_checkable
class NeighborSelectorProtocol(Protocol):
    def select(
        self, retrieval_result, budget_plan: BudgetPlan
    ) -> list[ContextItem]: ...


@runtime_checkable
class SummarySelectorProtocol(Protocol):
    def select(
        self, retrieval_result, budget_plan: BudgetPlan
    ) -> list[ContextItem]: ...


@runtime_checkable
class DeduplicatorProtocol(Protocol):
    def deduplicate(self, items: list[ContextItem]) -> list[ContextItem]: ...


@runtime_checkable
class OverlapReducerProtocol(Protocol):
    def reduce(self, items: list[ContextItem]) -> list[ContextItem]: ...


@runtime_checkable
class ContextCompressorProtocol(Protocol):
    def compress(
        self, items: list[ContextItem], budget_plan: BudgetPlan
    ) -> list[ContextItem]: ...


@runtime_checkable
class DependencyOrganizerProtocol(Protocol):
    def organize(
        self, primary: list[ContextItem], neighbors: list[ContextItem]
    ) -> list[ContextItem]: ...


@runtime_checkable
class SectionOrganizerProtocol(Protocol):
    def organize(
        self,
        primary: list[ContextItem],
        neighbors: list[ContextItem],
        summaries: list[ContextItem],
    ) -> list[ContextSection]: ...


@runtime_checkable
class ChunkPackerProtocol(Protocol):
    def pack(self, items: list[ContextItem]) -> list[ContextItem]: ...


@runtime_checkable
class SectionPackerProtocol(Protocol):
    def pack(self, sections: list[ContextSection]) -> list[ContextSection]: ...


@runtime_checkable
class ContextBundleBuilderProtocol(Protocol):
    def build(
        self,
        query: AssemblyQuery,
        intent: str,
        primary: list[ContextItem],
        neighbors: list[ContextItem],
        summaries: list[ContextItem],
        sections: list[ContextSection],
    ) -> ContextBundle: ...


@runtime_checkable
class PromptContextBuilderProtocol(Protocol):
    def build(self, bundle: ContextBundle) -> PromptContext: ...
