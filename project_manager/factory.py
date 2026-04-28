from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .contracts import ScopeLevel
from .config import ScopedProjectManagerConfig
from .context_management_agent import ContextManagementAgent
from .execution_agents import ArchitectureInstructionAgent, CodingExecutionAgent, DatabaseInstructionAgent, TestingExecutionAgent
from .manager_agent import ManagerAgent
from .task_decomposition_agent import TaskDecompositionAgent
from .task_management_agent import TaskManagementAgent
from .unit_task_rules import UnitTaskRuleEngine

@dataclass(slots=True)
class ScopedProjectManagerController:
    manager_agent: ManagerAgent
    context_agent: ContextManagementAgent
    task_decomposition_agent: TaskDecompositionAgent
    task_management_agent: TaskManagementAgent
    execution_agents: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def execute_request(
        self,
        *,
        raw_user_request: str,
        user_selected_scope: ScopeLevel | str | None = None,
        scope: ScopeLevel | str | None = None,
        extra_context: Mapping[str, Any] | None = None,
    ) -> Any:
        resolved_scope = user_selected_scope if user_selected_scope is not None else scope
        if resolved_scope is None:
            raise ValueError("Either 'user_selected_scope' or 'scope' is required.")

        return self.manager_agent.execute_request(
            raw_user_request=raw_user_request,
            user_selected_scope=ScopeLevel.parse(resolved_scope),
            extra_context=extra_context,
        )


def build_scoped_project_manager(*, config: Mapping[str, Any], llm_client: Any, index_engine: Any, metadata: Mapping[str, Any] | None = None) -> ScopedProjectManagerController:
    parsed = ScopedProjectManagerConfig.from_dict(config)
    context_agent = ContextManagementAgent(llm_client=llm_client, index_engine=index_engine, config=parsed.context)
    decomposition_agent = TaskDecompositionAgent(llm_client=llm_client, config=parsed.decomposition)
    manager_agent = ManagerAgent(llm_client=llm_client, config=parsed.manager, context_agent=context_agent, decomposition_agent=decomposition_agent, unit_rule_engine=UnitTaskRuleEngine())
    task_management_agent = TaskManagementAgent(config=parsed.task_management)
    execution_agents = {
        "coding_execution_agent": CodingExecutionAgent(name="coding_execution_agent", config=parsed.execution_agents["coding_execution_agent"]),
        "database_instruction_agent": DatabaseInstructionAgent(name="database_instruction_agent", config=parsed.execution_agents["database_instruction_agent"]),
        "architecture_instruction_agent": ArchitectureInstructionAgent(name="architecture_instruction_agent", config=parsed.execution_agents["architecture_instruction_agent"]),
        "testing_execution_agent": TestingExecutionAgent(name="testing_execution_agent", config=parsed.execution_agents["testing_execution_agent"]),
    }
    return ScopedProjectManagerController(manager_agent=manager_agent, context_agent=context_agent, task_decomposition_agent=decomposition_agent, task_management_agent=task_management_agent, execution_agents=execution_agents, metadata=dict(metadata or {}))
