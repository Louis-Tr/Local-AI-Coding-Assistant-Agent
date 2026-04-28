from __future__ import annotations

import pytest

pytest.importorskip("pydantic")

from project_manager.contracts import ScopeLevel
from project_manager.context_management_agent import ContextManagementAgent
from project_manager.factory import ScopedProjectManagerController
from project_manager.manager_agent import ManagerAgent


class _DummyManager:
    def __init__(self) -> None:
        self.kwargs = None

    def execute_request(self, **kwargs):
        self.kwargs = kwargs
        return {"ok": True, "scope": kwargs["user_selected_scope"]}


def _controller(manager: _DummyManager) -> ScopedProjectManagerController:
    return ScopedProjectManagerController(
        manager_agent=manager,
        context_agent=None,
        task_decomposition_agent=None,
        task_management_agent=None,
    )


def test_scope_level_parse_normalizes_strings() -> None:
    assert ScopeLevel.parse(" FEATURE ") == ScopeLevel.FEATURE


def test_controller_converts_scope_alias_before_manager() -> None:
    manager = _DummyManager()
    controller = _controller(manager)

    result = controller.execute_request(raw_user_request="x", scope="module")

    assert result["scope"] == ScopeLevel.MODULE
    assert manager.kwargs is not None
    assert manager.kwargs["user_selected_scope"] == ScopeLevel.MODULE


def test_controller_preserves_explicit_user_selected_scope() -> None:
    manager = _DummyManager()
    controller = _controller(manager)

    controller.execute_request(
        raw_user_request="x",
        user_selected_scope="unit",
    )

    assert manager.kwargs is not None
    assert manager.kwargs["user_selected_scope"] == ScopeLevel.UNIT


def test_agent_entrypoints_use_scopelevel_annotations() -> None:
    manager_scope_annotation = ManagerAgent.execute_request.__annotations__["user_selected_scope"]
    context_scope_annotation = ContextManagementAgent.gather_context_for_task.__annotations__["scope"]

    assert manager_scope_annotation is ScopeLevel
    assert context_scope_annotation is ScopeLevel
