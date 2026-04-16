from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True, frozen=True)
class AssemblyConfig:
    max_total_tokens: int = 8000
    max_total_chunks: int = 18
    max_primary_chunks: int = 8
    max_neighbor_chunks: int = 6
    max_summary_chunks: int = 4
    truncate_strategy: str = "tail"
    section_priorities: dict[str, int] = field(
        default_factory=lambda: {
            "primary_code": 100,
            "related_dependencies": 80,
            "summaries": 60,
        }
    )
