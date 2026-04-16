from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True, frozen=True)
class AssemblyQuery:
    raw_query: str
    intent: str
    target_token_budget: int
    max_chunks: int


@dataclass(slots=True, frozen=True)
class AssemblyPlan:
    include_primary: bool = True
    include_neighbors: bool = True
    include_summaries: bool = True
    include_dependencies: bool = True


@dataclass(slots=True, frozen=True)
class BudgetPlan:
    total_tokens: int
    primary_tokens: int
    neighbor_tokens: int
    summary_tokens: int
    reserve_tokens: int


@dataclass(slots=True, frozen=True)
class ContextItem:
    id: str
    file_path: str
    symbol_id: str | None
    item_type: str
    text: str
    score: float
    source: str
    token_count: int
    reasons: list[str] = field(default_factory=list)
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True, frozen=True)
class ContextSection:
    name: str
    priority: int
    items: list[ContextItem] = field(default_factory=list)
    token_count: int = 0


@dataclass(slots=True, frozen=True)
class ContextBundle:
    query: AssemblyQuery
    intent: str
    target_symbols: list[str] = field(default_factory=list)
    primary_items: list[ContextItem] = field(default_factory=list)
    neighbor_items: list[ContextItem] = field(default_factory=list)
    summary_items: list[ContextItem] = field(default_factory=list)
    sections: list[ContextSection] = field(default_factory=list)
    total_tokens: int = 0


@dataclass(slots=True, frozen=True)
class PromptContext:
    system_context: str
    repo_context: str
    task_context: str


@dataclass(slots=True, frozen=True)
class ContextAssemblyStats:
    input_candidates: int
    selected_items: int
    dropped_items: int
    total_tokens: int


@dataclass(slots=True, frozen=True)
class ContextAssemblyResult:
    bundle: ContextBundle
    prompt_context: PromptContext
    stats: ContextAssemblyStats
