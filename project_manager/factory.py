from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .atomic_dependency_planner import AtomicDependencyPlanner
from .coding_agent import CodingAgent
from .config import ProjectConfig
from .context_management_agent import ContextManagementAgent
from .contracts import FinalWorkflowResult
from .manager_agent import ManagerAgent
from .task_decomposition_agent import TaskDecompositionAgent
from .task_management_agent import TaskManagementAgent


@dataclass(slots=True)
class ProjectManagerController:
    manager_agent: ManagerAgent
    context_agent: ContextManagementAgent
    task_decomposition_agent: TaskDecompositionAgent
    task_management_agent: TaskManagementAgent
    atomic_dependency_planner: AtomicDependencyPlanner
    coding_agent: CodingAgent
    index_controller: Any
    metadata: dict[str, Any] = field(default_factory=dict)

    def execute_request(
        self,
        *,
        raw_user_request: str,
        extra_context: Mapping[str, Any] | None = None,
        generate_code: bool = True,
        **_: Any,
    ) -> FinalWorkflowResult:
        """
        New workflow: user scope is not required.
        Extra keyword arguments are accepted only for old caller compatibility and ignored.
        """
        return self.manager_agent.execute_request(
            raw_user_request=raw_user_request,
            extra_context=extra_context,
            generate_code=generate_code,
        )

    def run_indexing(self) -> Any:
        method = getattr(self.index_controller, "run_indexing", None)
        if not callable(method):
            raise RuntimeError("Index controller does not expose run_indexing().")
        return method()

    def rebuild_index(self) -> Any:
        method = getattr(self.index_controller, "rebuild_index", None)
        if not callable(method):
            raise RuntimeError("Index controller does not expose rebuild_index().")
        return method()

    def get_index_status(self) -> Any:
        method = getattr(self.index_controller, "get_index_status", None)
        if not callable(method):
            raise RuntimeError("Index controller does not expose get_index_status().")
        return method()


# Backward-compatible exported name.
ScopedProjectManagerController = ProjectManagerController


def build_project_manager(
    *,
    project_config: ProjectConfig,
    llm_client: Any | None = None,
    index_controller: Any | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> ProjectManagerController:
    context_agent = ContextManagementAgent.build(
        project_config=project_config,
        llm_client=llm_client,
        index_controller=index_controller,
    )
    decomposition_agent = TaskDecompositionAgent.build(
        project_config=project_config,
        llm_client=llm_client,
    )
    task_management_agent = TaskManagementAgent.build(project_config=project_config)
    coding_agent = CodingAgent.build(
        project_config=project_config,
        llm_client=llm_client,
    )
    atomic_dependency_planner = AtomicDependencyPlanner.build(project_config=project_config, llm_client=llm_client)
    manager_agent = ManagerAgent.build(
        project_config=project_config,
        context_agent=context_agent,
        decomposition_agent=decomposition_agent,
        task_management_agent=task_management_agent,
        atomic_dependency_planner=atomic_dependency_planner,
        coding_agent=coding_agent,
        llm_client=llm_client,
    )
    return ProjectManagerController(
        manager_agent=manager_agent,
        context_agent=context_agent,
        task_decomposition_agent=decomposition_agent,
        task_management_agent=task_management_agent,
        atomic_dependency_planner=atomic_dependency_planner,
        coding_agent=coding_agent,
        index_controller=context_agent.index_controller,
        metadata=dict(metadata or {}),
    )


# Backward-compatible builder name.
def build_scoped_project_manager(
    *,
    project_config: ProjectConfig,
    llm_client: Any | None = None,
    index_controller: Any | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> ProjectManagerController:
    return build_project_manager(
        project_config=project_config,
        llm_client=llm_client,
        index_controller=index_controller,
        metadata=metadata,
    )
