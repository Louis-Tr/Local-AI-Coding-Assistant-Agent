from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from LLM.client import LLMClient
from common.data_class import AgentStatus
from project_manager.context_management_agent import ContextManagementAgent
from project_manager.manager_agent import ManagerAgent
from project_manager.task_decomposition_agent import TaskDecompositionAgent
from project_manager.task_management_agent import TaskManagementAgent
from indexing_engine.engine import IndexEngine, EngineConfig

from LLM.factory import build_llm_client


def load_json_config(config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path).expanduser().resolve()

    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError("Config file must be a JSON object")

    return data


def resolve_repo_root(config: dict[str, Any], config_path: str | Path) -> Path:
    raw_repo_root = config.get("repo_root")
    if not raw_repo_root:
        raise ValueError("Missing 'repo_root' in config")

    config_dir = Path(config_path).expanduser().resolve().parent
    repo_root = Path(raw_repo_root)

    if not repo_root.is_absolute():
        repo_root = (config_dir / repo_root).resolve()
    else:
        repo_root = repo_root.resolve()

    if not repo_root.exists():
        raise FileNotFoundError(f"Repo root does not exist: {repo_root}")

    return repo_root


def get_openai_api_key(config: dict[str, Any]) -> str | None:
    value = config.get("openai_api_key")
    if value is not None and not isinstance(value, str):
        raise ValueError("'openai_api_key' must be a string")
    return value


def get_index_engine_config(config: dict[str, Any]) -> dict[str, Any]:
    value = config.get("index_engine", {})
    if not isinstance(value, dict):
        raise ValueError("'index_engine' must be an object")
    return value


def get_project_manager_config(config: dict[str, Any]) -> dict[str, Any]:
    value = config.get("project_manager", {})
    if not isinstance(value, dict):
        raise ValueError("'project_manager' must be an object")
    return value


def build_index_engine(
    *,
    repo_root: Path,
    index_engine_config: dict[str, Any],
) -> IndexEngine:
    config = EngineConfig(
        repo_root=str(repo_root),
        snapshot_dir=index_engine_config["snapshot_dir"],
        index_dir=index_engine_config["index_dir"],
        supported_languages=index_engine_config.get("supported_languages", []),
        retrieval=index_engine_config.get("retrieval", {}),
    )
    return IndexEngine(config=config)


def build_project_manager_llm_clients(
    *,
    openai_api_key: str | None,
    project_manager_config: dict[str, Any],
) -> dict[str, LLMClient | None]:
    default_model = project_manager_config.get("default_model")

    manager_cfg = project_manager_config.get("manager", {})
    context_cfg = project_manager_config.get("context_management_agent", {})
    decompose_cfg = project_manager_config.get("task_decompose_agent", {})
    task_management_cfg = project_manager_config.get("task_management_agent", {})

    def make_client(agent_cfg: dict[str, Any]) -> LLMClient | None:
        model = agent_cfg.get("model") or default_model
        provider_name = agent_cfg.get("provider", "openai")
        strict_json = agent_cfg.get("strict_json", True)
        max_retries = agent_cfg.get("max_retries", 1)

        if provider_name == "openai" and not openai_api_key:
            raise ValueError("Missing openai_api_key in config")

        return build_llm_client(
            provider_name=provider_name,
            api_key=openai_api_key,
            default_model=model,
            strict_json=strict_json,
            max_retries=max_retries,
        )

    return {
        "manager": make_client(manager_cfg),
        "context": make_client(context_cfg),
        "decompose": make_client(decompose_cfg),
        "task_management": make_client(task_management_cfg),
    }


def build_manager_from_config(
    *,
    repo_root: Path,
    openai_api_key: str | None,
    index_engine_config: dict[str, Any],
    project_manager_config: dict[str, Any],
    index_engine: IndexEngine,
) -> ManagerAgent:
    default_model = project_manager_config.get("default_model")
    if default_model is not None and not isinstance(default_model, str):
        raise ValueError("'project_manager.default_model' must be a string")

    manager_cfg = project_manager_config.get("manager", {})
    context_cfg = project_manager_config.get("context_management_agent", {})
    decompose_cfg = project_manager_config.get("task_decompose_agent", {})
    task_management_cfg = project_manager_config.get("task_management_agent", {})

    if not isinstance(manager_cfg, dict):
        raise ValueError("'project_manager.manager' must be an object")
    if not isinstance(context_cfg, dict):
        raise ValueError("'project_manager.context_management_agent' must be an object")
    if not isinstance(decompose_cfg, dict):
        raise ValueError("'project_manager.task_decompose_agent' must be an object")
    if not isinstance(task_management_cfg, dict):
        raise ValueError("'project_manager.task_management_agent' must be an object")

    manager_model = manager_cfg.get("model") or default_model
    context_model = context_cfg.get("model") or default_model
    decompose_model = decompose_cfg.get("model") or default_model
    task_management_model = task_management_cfg.get("model") or default_model

    manager = ManagerAgent(
        id=manager_cfg.get("id", "manager_1"),
        name=manager_cfg.get("name", "manager_agent"),
        status=AgentStatus.IDLE,
        model_name=manager_model,
        metadata={
            "repo_root": str(repo_root),
            "openai_api_key": openai_api_key,
            "index_engine_config": index_engine_config,
            "system_instruction": manager_cfg.get("system_instruction", {}),
            "agent_config": manager_cfg,
        },
    )

    context_agent = ContextManagementAgent(
        id=context_cfg.get("id", "context_1"),
        name=context_cfg.get("name", "context_management_agent"),
        status=AgentStatus.IDLE,
        model_name=context_model,
        metadata={
            "repo_root": str(repo_root),
            "openai_api_key": openai_api_key,
            "index_engine_config": index_engine_config,
            "system_instruction": context_cfg.get("system_instruction", {}),
            "agent_config": context_cfg,
        },
    )
    context_agent.index_engine = index_engine

    decompose_agent = TaskDecompositionAgent(
        id=decompose_cfg.get("id", "task_decompose_1"),
        name=decompose_cfg.get("name", "task_decompose_agent"),
        status=AgentStatus.IDLE,
        model_name=decompose_model,
        metadata={
            "repo_root": str(repo_root),
            "openai_api_key": openai_api_key,
            "index_engine_config": index_engine_config,
            "system_instruction": decompose_cfg.get("system_instruction", {}),
            "agent_config": decompose_cfg,
        },
    )

    task_management_agent = TaskManagementAgent(
        id=task_management_cfg.get("id", "task_management_1"),
        name=task_management_cfg.get("name", "task_management_agent"),
        status=AgentStatus.IDLE,
        model_name=task_management_model,
        metadata={
            "repo_root": str(repo_root),
            "openai_api_key": openai_api_key,
            "index_engine_config": index_engine_config,
            "system_instruction": task_management_cfg.get("system_instruction", {}),
            "agent_config": task_management_cfg,
        },
    )

    manager.context_management_agents.append(context_agent)
    manager.task_decomposition_agents.append(decompose_agent)
    manager.task_management_agents.append(task_management_agent)

    llm_clients = build_project_manager_llm_clients(
        openai_api_key=openai_api_key,
        project_manager_config=project_manager_config,
    )

    manager.assign_llm_to_agents(
        manager_client=llm_clients["manager"],
        context_client=llm_clients["context"],
        decompose_client=llm_clients["decompose"],
        task_management_client=llm_clients["task_management"],
        manager_model=manager_model,
        context_model=context_model,
        decompose_model=decompose_model,
        task_management_model=task_management_model,
    )

    print("LLM clients:")
    print(llm_clients)

    print("Context agent llm:", context_agent.llm_client)
    print("Decompose agent llm:", decompose_agent.llm_client)
    print("Task mgmt agent llm:", task_management_agent.llm_client)

    return manager


def bootstrap_app(config_path: str | Path) -> dict[str, Any]:
    config = load_json_config(config_path)

    repo_root = resolve_repo_root(config, config_path)
    openai_api_key = get_openai_api_key(config)
    index_engine_config = get_index_engine_config(config)
    project_manager_config = get_project_manager_config(config)

    index_engine = build_index_engine(
        repo_root=repo_root,
        index_engine_config=index_engine_config,
    )

    manager = build_manager_from_config(
        repo_root=repo_root,
        openai_api_key=openai_api_key,
        index_engine_config=index_engine_config,
        project_manager_config=project_manager_config,
        index_engine=index_engine,
    )

    return {
        "config_path": str(Path(config_path).expanduser().resolve()),
        "repo_root": str(repo_root),
        "openai_api_key": openai_api_key,
        "index_engine_config": index_engine_config,
        "project_manager_config": project_manager_config,
        "index_engine": index_engine,
        "manager": manager,
    }


def main(config_path: str | Path = ".super_agent.config.json") -> dict[str, Any]:
    app_state = bootstrap_app(config_path)

    print("App bootstrapped successfully")
    print(f"Config path: {app_state['config_path']}")
    print(f"Repo root: {app_state['repo_root']}")
    print(f"Manager model: {app_state['manager'].model_name}")

    return app_state


if __name__ == "__main__":
    main()
