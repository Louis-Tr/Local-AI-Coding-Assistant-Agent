from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from project_manager import ProjectConfig, build_scoped_project_manager


class FakeIndexStatus:
    has_index = True


class FakeIndexController:
    def run_indexing(self):
        return {"status": "success"}

    def get_index_status(self):
        return FakeIndexStatus()

    def get_project_structure(self):
        return {
            "files": ["backend/routes/math.py"],
            "symbols": ["register_routes", "subtract"],
            "routes": ["GET /health"],
        }

    def retrieve_context(self, request: Any):
        return {
            "units": [
                {
                    "unit_id": "file:backend/routes/math.py",
                    "path": "backend/routes/math.py",
                    "content": "def register_routes(app):\n    @app.get('/health')\n    def health():\n        return {'ok': True}\n",
                    "metadata": {"kind": "file"},
                }
            ]
        }

    def search_full_text(self, query: str):
        return [{"path": "backend/routes/math.py", "match": query}]

    def get_file_context(self, path: str):
        return {"path": path, "content": "existing route file"}


class FakeLLM:
    def complete_json(self, *, model: str, messages: list[dict[str, str]], response_schema: dict[str, Any], name: str):
        if name == "project_manager.context.plan":
            return {
                "task_id": "forced_by_agent",
                "task_description": "forced_by_agent",
                "fixed_task_scope": "module",
                "reasoning_summary": "Need route file and route pattern.",
                "target_paths": ["backend/routes/math.py"],
                "target_symbols": [],
                "target_routes": [],
                "target_schemas": [],
                "include_dependencies": True,
                "include_usages": True,
                "dependency_depth": 1,
                "max_tokens": 8000,
                "needs": [],
            }
        if name == "project_manager.context.review":
            return {
                "confidence": 0.92,
                "sufficient": True,
                "missing_context": [],
                "retry_queries": [],
                "outside_scope_context_required": False,
                "reasoning_summary": "Context includes target route file and pattern.",
            }
        if name == "project_manager.manager.optimize_task":
            return {
                "optimized_request": "Add a backend GET /subtract route in backend/routes/math.py that returns a-b.",
                "target": {"type": "route", "name": "subtract route", "path": "backend/routes/math.py", "symbol": "register_routes", "route": "GET /subtract", "schema_name": None},
                "domain": "backend",
                "constraints": ["Follow existing route style."],
                "expected_outcome": "GET /subtract returns subtraction result.",
                "missing_information": [],
                "user_selected_scope": "module",
            }
        if name == "project_manager.manager.review_task_readiness":
            user_prompt = messages[-1]["content"]
            if '"scope": "unit"' in user_prompt:
                return {
                    "task_id": "forced_by_agent",
                    "is_execution_ready": True,
                    "needs_decomposition": False,
                    "blocked": False,
                    "confidence": 0.9,
                    "recommended_next_scope": None,
                    "missing_requirements": [],
                    "reasoning_summary": "Unit task is bounded to one route file.",
                }
            return {
                "task_id": "forced_by_agent",
                "is_execution_ready": False,
                "needs_decomposition": True,
                "blocked": False,
                "confidence": 0.86,
                "recommended_next_scope": "file",
                "missing_requirements": [],
                "reasoning_summary": "Module task needs lower-level decomposition.",
            }
        if name == "project_manager.decompose.one_level":
            user_prompt = messages[-1]["content"]
            if "Current scope: module" in user_prompt:
                to_scope = "file"
                description = "Edit backend/routes/math.py to add subtract route."
            else:
                to_scope = "unit"
                description = "Implement GET /subtract handler in backend/routes/math.py."
            return {
                "parent_task_id": "forced_by_agent",
                "from_scope": "module",
                "to_scope": to_scope,
                "child_tasks": [
                    {
                        "task_description": description,
                        "scope": to_scope,
                        "expected_output": "Subtract route code is generated.",
                        "target": {"type": "route", "name": "subtract route", "path": "backend/routes/math.py", "symbol": "register_routes", "route": "GET /subtract", "schema_name": None},
                        "dependencies": [],
                        "file_operation": "edit_existing",
                        "files_to_edit": ["backend/routes/math.py"],
                        "files_to_create": [],
                    }
                ],
                "notes": ["One bounded child task."],
            }
        if name == "project_manager.coding.generate_code":
            return {
                "task_id": "forced_by_agent",
                "status": "generated",
                "summary": "Generated subtract route patch.",
                "changes": [
                    {
                        "path": "backend/routes/math.py",
                        "operation": "update",
                        "language": "python",
                        "content": "def register_routes(app):\n    @app.get('/subtract')\n    def subtract(a: int, b: int):\n        return {'result': a - b}\n",
                        "diff": "",
                        "explanation": "Adds GET /subtract route.",
                    }
                ],
                "verification_steps": ["Run route tests."],
                "notes": [],
            }
        raise AssertionError(f"Unhandled LLM task: {name}")


def test_full_manager_context_decompose_task_management_and_coding_flow():
    with TemporaryDirectory() as d:
        cfg = ProjectConfig.from_dict(
            {
                "indexing_config": {"repo_root": str(Path(d) / "repo"), "index_store_dir": str(Path(d) / ".index")},
                "openai_api_key": "test",
                "context_agent": {"model": "fake", "system_instruction": "json"},
                "decompose_agent": {"model": "fake", "system_instruction": "json"},
                "task_agent": {"model": "fake", "system_instruction": "json"},
                "manager_agent": {"model": "fake", "system_instruction": "json"},
                "coding_agent": {"model": "fake", "system_instruction": "json"},
            }
        )
        controller = build_scoped_project_manager(
            project_config=cfg,
            llm_client=FakeLLM(),
            index_controller=FakeIndexController(),
        )

        result = controller.execute_request(
            raw_user_request="Add backend route that returns subtract of two numbers.",
            user_selected_scope="module",
        )

        assert result.status == "completed"
        assert result.final_unit_tasks
        assert result.final_unit_tasks[0].file_operation == "edit_existing"
        assert result.final_unit_tasks[0].files_to_edit == ["backend/routes/math.py"]
        assert result.task_management_result is not None
        assert result.task_management_result.accepted_task_count == 1
        assert result.generated_code_results
        assert result.generated_code_results[0].status == "generated"
        assert result.generated_code_results[0].changes[0].path == "backend/routes/math.py"
