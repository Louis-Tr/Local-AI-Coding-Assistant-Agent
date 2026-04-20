from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from LLM.client import LLMClient
from LLM.data_class import LLMRequest, LLMResponse, LLMUsage
from indexing_engine.engine.config import EngineConfigLoader
from indexing_engine.engine.index_engine import IndexEngine
from project_manager.context_management_agent import ContextManagementAgent
from project_manager.manager_agent import ManagerAgent
from project_manager.task_decomposition_agent import TaskScopeSize
from project_manager.task_decomposition_agent import TaskDecompositionAgent
from project_manager.task_management_agent import TaskManagementAgent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)


class MockProjectManagerProvider:
    provider_name = "mock-project-manager"

    def generate(self, request: LLMRequest) -> LLMResponse:
        task_name = str(request.metadata.get("task_name", ""))
        logger.info("Mock provider generate task_name=%s", task_name)

        payload: dict[str, object]
        if task_name == "project_manager.task_decomposition":
            payload = {
                "tasks": [
                    {
                        "id": "task_1",
                        "title": "Review current architecture connections",
                        "description": "Inspect wiring between project_manager and index_engine.",
                        "target_department": "coding",
                    },
                    {
                        "id": "task_2",
                        "title": "Implement and validate",
                        "description": "Apply updates and run local checks.",
                        "target_department": "coding",
                    },
                ]
            }
        elif task_name == "project_manager.context_query_builder":
            payload = {"query": "entrypoints, factories, manager/context interaction"}
        elif task_name == "project_manager.task_assignment":
            payload = {
                "task_id": "mock_task",
                "target_department": "coding",
                "assignment_reason": "Mock local routing for simulation",
            }
        else:
            payload = {"ok": True}

        return LLMResponse(
            content=json.dumps(payload),
            model=request.model or "mock-model",
            provider=self.provider_name,
            usage=LLMUsage(input_tokens=0, output_tokens=0, total_tokens=0),
            raw={"task_name": task_name},
        )


def pick_scope(raw: str) -> TaskScopeSize:
    normalized = raw.strip().lower()
    if normalized == "small":
        return TaskScopeSize.SMALL
    if normalized == "large":
        return TaskScopeSize.LARGE
    return TaskScopeSize.MEDIUM


def build_mock_manager():
    config = EngineConfigLoader().load("simple_project")
    logger.info("Loaded EngineConfig repo_root=%s", config.repo_root_path)
    index_engine = IndexEngine(config)

    provider = MockProjectManagerProvider()
    manager = ManagerAgent(
        id="pm_manager_1",
        name="PM Manager Agent 1",
        llm_client=LLMClient(
            provider=provider, default_model="mock-model", strict_json=True
        ),
        model_name="mock-model",
    )
    decomposition_agent = TaskDecompositionAgent(
        id="pm_decomposition_1",
        name="PM Task Decomposition Agent 1",
        llm_client=LLMClient(
            provider=provider, default_model="mock-model", strict_json=True
        ),
        model_name="mock-model",
    )
    context_agent = ContextManagementAgent(
        id="pm_context_1",
        name="PM Context Agent 1",
        llm_client=LLMClient(
            provider=provider, default_model="mock-model", strict_json=True
        ),
        model_name="mock-model",
        index_engine=index_engine,
    )
    task_agent = TaskManagementAgent(
        id="pm_task_1",
        name="PM Task Management Agent 1",
        llm_client=LLMClient(
            provider=provider, default_model="mock-model", strict_json=True
        ),
        model_name="mock-model",
    )

    manager.task_decomposition_agents.append(decomposition_agent)
    manager.context_management_agents.append(context_agent)
    manager.task_management_agents.append(task_agent)

    return manager


def print_header() -> None:
    print("=" * 80)
    print("PROJECT MANAGER MOCK UI")
    print("=" * 80)
    print("Commands:")
    print("  /scope small|medium|large")
    print("  /reindex")
    print("  /quit")
    print("-" * 80)


def main() -> int:
    manager = build_mock_manager()
    scope = TaskScopeSize.MEDIUM
    print_header()

    while True:
        try:
            user_input = input("\nmock-ui> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            return 0

        if not user_input:
            continue
        if user_input == "/quit":
            print("Goodbye.")
            return 0
        if user_input.startswith("/scope "):
            scope = pick_scope(user_input.replace("/scope ", "", 1))
            print(f"Scope set to: {scope.value}")
            continue
        if user_input == "/reindex":
            manager.context_management_agents[0].index_engine.build_indexes()
            print("Reindex completed.")
            continue

        result = manager.execute_project_request(
            request=user_input,
            scope_size=scope,
        )
        print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    raise SystemExit(main())
