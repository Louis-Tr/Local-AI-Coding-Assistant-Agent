from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("pydantic")

from project_manager.contracts import ScopeLevel
from project_manager.factory import build_scoped_project_manager


class _FakeIndexEngine:
    def get_project_structure(self) -> dict[str, Any]:
        return {
            "repo_root": "simple_project",
            "paths": ["main.py", "api/routes.py"],
        }

    def retrieve(self, query: str, scope: str = "auto") -> dict[str, Any]:
        return {
            "query": query,
            "scope": scope,
            "matches": [
                {
                    "type": "file",
                    "path": "api/routes.py",
                    "summary": "FastAPI routes entrypoint",
                }
            ],
        }



def test_comprehensive_request_with_simple_project(monkeypatch) -> None:
    def _fake_run_llm_json(*, name: str, **_: Any):
        if name == "project_manager_scoped.context.plan":
            return (
                {
                    "task_id": "ignored",
                    "task_description": "ignored",
                    "fixed_task_scope": "unit",
                    "reasoning_summary": "Need route-level evidence.",
                    "needs": [
                        {
                            "scope": "file",
                            "query": "api/routes.py cognito auth",
                            "reason": "Locate API route handlers.",
                            "priority": 1,
                            "max_depth": 5,
                            "include_inbound_usage": True,
                        }
                    ],
                },
                {},
            )
        if name == "project_manager_scoped.context.review":
            return (
                {
                    "confidence": 0.98,
                    "sufficient": True,
                    "missing_context": [],
                    "retry_queries": [],
                    "outside_scope_context_required": False,
                    "reasoning_summary": "Enough evidence to execute one unit task.",
                },
                {},
            )
        if name == "project_manager_scoped.manager.optimize_task":
            return (
                {
                    "optimized_request": "Implement validation of Cognito access token in api/routes.py function validate_access_token and test expected response contract.",
                    "target": {
                        "type": "function",
                        "name": "validate_access_token",
                        "path": "api/routes.py",
                        "symbol": "validate_access_token",
                    },
                    "domain": "authentication",
                    "constraints": ["Use Cognito public keys."],
                    "expected_outcome": "Function accepts Authorization input and returns validated claims; tests should verify invalid token rejection.",
                    "missing_information": [],
                    "user_selected_scope": "unit",
                },
                {},
            )
        raise AssertionError(f"Unexpected LLM call: {name}")

    monkeypatch.setattr("project_manager.context_management_agent.run_llm_json", _fake_run_llm_json)
    monkeypatch.setattr("project_manager.manager_agent.run_llm_json", _fake_run_llm_json)

    controller = build_scoped_project_manager(
        config={"default_model": "mock-model"},
        llm_client=object(),
        index_engine=_FakeIndexEngine(),
        metadata={"project": "simple_project"},
    )

    result = controller.execute_request(
        raw_user_request="Adding cognito authentication to the API routes by implement validation access token with cognito public keys.",
        user_selected_scope="unit",
    )

    assert result.status == "ok"
    assert result.user_selected_scope == ScopeLevel.UNIT
    assert len(result.final_unit_tasks) == 1
    assert "Cognito" in result.final_unit_tasks[0].instruction
