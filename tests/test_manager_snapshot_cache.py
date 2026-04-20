from __future__ import annotations

import json
import sys
import types
from pathlib import Path

sys.modules.setdefault("openai", types.SimpleNamespace(OpenAI=object))

from controller.build_controller import BuildController
from controller.config_controller import ConfigController


def _base_config(snapshot_dir: str) -> dict:
    return {
        "repo_root": ".",
        "project_manager": {
            "snapshot_dir": snapshot_dir,
            "default_model": "mock-model",
            "manager": {
                "provider_name": "mock",
                "model": "",
                "system_instruction": "",
                "analysis_prompt_template": "{raw_request}",
                "analysis_response_schema": {
                    "type": "object",
                    "properties": {
                        "optimized_request": {"type": "string"},
                        "manager_output": {"type": "object"},
                        "workflow_plan": {"type": "array"},
                    },
                    "required": [
                        "optimized_request",
                        "manager_output",
                        "workflow_plan",
                    ],
                },
                "strict_validation": False,
                "allow_fallback": True,
            },
            "context_management_agent": {
                "provider_name": "mock",
                "model": "",
                "system_instruction": "",
                "context_response_schema": {"type": "object", "properties": {}},
            },
            "task_decomposition_agent": {
                "provider_name": "mock",
                "model": "",
                "system_instruction": "",
                "strict_validation": False,
                "allow_fallback": True,
                "decomposition_layers": [
                    {
                        "name": "unit",
                        "order": 1,
                        "enabled": True,
                        "produces_level": "unit",
                        "system_instruction": "",
                        "prompt_template": "{request}",
                        "response_schema": {
                            "type": "object",
                            "properties": {},
                        },
                    }
                ],
            },
            "task_management_agent": {
                "provider_name": "mock",
                "model": "",
                "system_instruction": "",
                "assignment_response_schema": {
                    "type": "object",
                    "properties": {},
                },
            },
        },
    }


def test_config_controller_requires_project_manager_snapshot_dir() -> None:
    config = _base_config(snapshot_dir="")

    try:
        ConfigController().prepare_config(config)
    except ValueError as exc:
        assert "project_manager.snapshot_dir" in str(exc)
    else:
        raise AssertionError("Expected ValueError for missing project_manager.snapshot_dir")


def test_manager_execution_snapshot_is_written(tmp_path: Path) -> None:
    snapshot_dir = tmp_path / "manager_snapshots"
    config = ConfigController().prepare_config(_base_config(str(snapshot_dir)))
    controller = BuildController.build_project_manager_controller(config=config)

    result = controller.manager_agent.execute_request(request="add feature")

    assert result["status"] in {"ok", "fallback"}
    snapshot_files = list(snapshot_dir.glob("*.json"))
    assert len(snapshot_files) == 1

    payload = json.loads(snapshot_files[0].read_text(encoding="utf-8"))
    assert payload["status"] in {"ok", "fallback"}
    assert payload["request"] == "add feature"
    assert payload["execution_log"]
    assert any(
        item.get("agent") == "manager_agent" for item in payload["execution_log"]
    )
