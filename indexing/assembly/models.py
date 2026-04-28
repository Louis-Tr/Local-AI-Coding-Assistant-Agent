from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ContextBudget:
    max_items: int = 30
    max_chars: int = 16000


@dataclass(frozen=True, slots=True)
class ContextItem:
    entity_id: str
    stable_key: str
    entity_type: str
    display_name: str
    file_path: str | None
    start_line: int | None
    end_line: int | None
    reason: str
    score: float


@dataclass(frozen=True, slots=True)
class AssembledContext:
    items: tuple[ContextItem, ...]
    text: str
    warnings: tuple[str, ...] = ()
