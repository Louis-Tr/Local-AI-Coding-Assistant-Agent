from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(slots=True, frozen=True)
class ExecutionAgentConfig:
    model: str = ""
    system_instruction: str = ""
    enabled: bool = True


@dataclass(slots=True)
class BaseExecutionAgent:
    """
    Placeholder execution boundary.

    Future responsibility:
    - receive one execution-ready unit task
    - perform one bounded execution action
    - return result, changed files, verification notes

    Current responsibility:
    - return a stable placeholder response without modifying the repo.
    """

    name: str
    config: ExecutionAgentConfig

    def execute_task(self, *, task: Mapping[str, Any], context: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {
            "agent": self.name,
            "status": "placeholder_not_executed",
            "task": dict(task),
            "context": dict(context or {}),
            "changed_files": [],
            "notes": ["Execution agent placeholder only. No repository changes performed."],
        }


class CodingExecutionAgent(BaseExecutionAgent):
    pass


class DatabaseInstructionAgent(BaseExecutionAgent):
    pass


class ArchitectureInstructionAgent(BaseExecutionAgent):
    pass


class TestingExecutionAgent(BaseExecutionAgent):
    pass
