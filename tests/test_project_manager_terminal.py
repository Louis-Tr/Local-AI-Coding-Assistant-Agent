# tests/test_project_manager_terminal.py
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from LLM.provider import OpenAIProvider
from indexing_engine.engine.index_engine import IndexEngine
from indexing_engine.engine.config import EngineConfigLoader
from project_manager.config import ProjectManagerModelConfig
from project_manager.factory import build_project_manager_agents
from project_manager.task_decomposition_agent import TaskScopeSize


CONFIG_PATH = ROOT_DIR / "config.json"
TEST_PROJECT_PATH = ROOT_DIR / "simple_project"
logger = logging.getLogger(__name__)


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def pick_scope_size(raw: str) -> TaskScopeSize:
    normalized = raw.strip().lower()
    if normalized == "small":
        return TaskScopeSize.SMALL
    if normalized == "large":
        return TaskScopeSize.LARGE
    return TaskScopeSize.MEDIUM


def print_header() -> None:
    print("=" * 80)
    print("PROJECT MANAGER + INDEX ENGINE TERMINAL SIMULATOR")
    print("=" * 80)
    print(f"Test repo: {TEST_PROJECT_PATH}")
    print("Commands:")
    print("  /scope small|medium|large")
    print("  /reindex")
    print("  /quit")
    print("-" * 80)


def print_json_block(title: str, value: Any) -> None:
    print(f"\n[{title}]")
    try:
        print(json.dumps(value, indent=2, default=str))
    except Exception:
        print(str(value))


def bootstrap_index_engine() -> IndexEngine:
    config = EngineConfigLoader().load(str(TEST_PROJECT_PATH))
    logger.info("Loaded EngineConfig repo_root=%s", config.repo_root_path)
    return IndexEngine(config)


def smoke_test_index_engine(index_engine: IndexEngine) -> None:
    print("\n[IndexEngine] building indexes...")
    result = index_engine.build_indexes()

    print_json_block(
        "INDEX BUILD SUMMARY",
        {
            "ingestion_type": type(result.get("ingestion")).__name__,
            "extraction_type": type(result.get("extraction")).__name__,
            "indexing_type": type(result.get("indexing")).__name__,
        },
    )

    print("\n[IndexEngine] retrieval smoke test...")
    retrieval = index_engine.retrieve("main entrypoint and important functions")
    assembly = index_engine.assemble("main entrypoint and important functions")

    print_json_block("RETRIEVAL TYPE", type(retrieval).__name__)
    print_json_block("ASSEMBLY TYPE", type(assembly).__name__)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    )
    load_dotenv()

    if not TEST_PROJECT_PATH.exists():
        print(f"ERROR: test repo not found: {TEST_PROJECT_PATH}")
        return 1

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("ERROR: OPENAI_API_KEY missing in .env")
        return 1

    raw_config = load_json(CONFIG_PATH)
    pm_config = ProjectManagerModelConfig.from_dict(
        raw_config.get("models", {}).get("project_manager")
    )

    provider = OpenAIProvider(
        api_key=api_key,
        default_model="gpt-5.2-mini",
    )
    logger.info("OpenAI provider initialized with model=gpt-5.2-mini")

    index_engine = bootstrap_index_engine()

    manager_agents, decomposition_agents, context_agents, task_agents = (
        build_project_manager_agents(
            provider=provider,
            pm_config=pm_config,
            index_engine=index_engine,   # factory should pass this into context agents
        )
    )

    if not manager_agents:
        print("ERROR: no manager agent created")
        return 1

    manager = manager_agents[0]
    logger.info("Selected manager agent id=%s", manager.id)
    scope_size = TaskScopeSize.MEDIUM

    print_header()
    print(f"Using manager: {manager.name} ({manager.id})")
    print(f"Initial scope: {scope_size.value}")
    print(
        f"Pools => manager={len(manager_agents)}, "
        f"decomposition={len(decomposition_agents)}, "
        f"context={len(context_agents)}, "
        f"task={len(task_agents)}"
    )

    try:
        smoke_test_index_engine(index_engine)
    except Exception as exc:
        print(f"\nERROR during indexing smoke test: {type(exc).__name__}: {exc}")
        return 1

    while True:
        try:
            user_input = input("\npm> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            return 0

        if not user_input:
            continue

        if user_input == "/quit":
            print("Goodbye.")
            return 0

        if user_input == "/reindex":
            try:
                smoke_test_index_engine(index_engine)
            except Exception as exc:
                print(f"ERROR: {type(exc).__name__}: {exc}")
            continue

        if user_input.startswith("/scope "):
            raw_scope = user_input.replace("/scope ", "", 1)
            scope_size = pick_scope_size(raw_scope)
            print(f"Scope changed to: {scope_size.value}")
            continue

        print("\n[ProjectManager] executing...\n")

        try:
            result = manager.execute_project_request(
                request=user_input,
                scope_size=scope_size,
            )
            print_json_block("PROJECT MANAGER RESULT", result)
        except Exception as exc:
            print(f"ERROR: {type(exc).__name__}: {exc}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
