# app/project_manager/config.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

DEFAULT_PM_AGENT_COUNT = 1
DEFAULT_PM_MODEL = "gpt-5.4-mini-2026-03-17"


def _normalize_count(value: Any) -> int:
    if value in (None, "", 0, "0"):
        return DEFAULT_PM_AGENT_COUNT
    try:
        parsed = int(value)
        return parsed if parsed > 0 else DEFAULT_PM_AGENT_COUNT
    except (TypeError, ValueError):
        return DEFAULT_PM_AGENT_COUNT


def _normalize_model(value: Any) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return DEFAULT_PM_MODEL


@dataclass(slots=True)
class AgentModelConfig:
    number: int = DEFAULT_PM_AGENT_COUNT
    model: str = DEFAULT_PM_MODEL

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AgentModelConfig":
        data = data or {}
        return cls(
            number=_normalize_count(data.get("number")),
            model=_normalize_model(data.get("model")),
        )


@dataclass(slots=True)
class ProjectManagerModelConfig:
    manager_agent: AgentModelConfig
    task_decomposition_agent: AgentModelConfig
    context_management_agent: AgentModelConfig
    task_management_agent: AgentModelConfig

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "ProjectManagerModelConfig":
        data = data or {}
        return cls(
            manager_agent=AgentModelConfig.from_dict(data.get("manager_agent")),
            task_decomposition_agent=AgentModelConfig.from_dict(
                data.get("task_decomposition_agent")
            ),
            context_management_agent=AgentModelConfig.from_dict(
                data.get("context_management_agent")
            ),
            task_management_agent=AgentModelConfig.from_dict(
                data.get("task_management_agent")
            ),
        )
