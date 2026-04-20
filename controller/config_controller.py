from __future__ import annotations

import copy
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ConfigController:
    """
    Prepares application config for downstream builders.

    Responsibilities:
    - load config from a file path when needed
    - accept an already-loaded config dict
    - normalize aliases and defaults
    - validate required top-level sections
    - return a prepared config dict for BuildController and other builders
    """

    metadata: dict[str, Any] = field(default_factory=dict)

    def load_from_file(self, path: str | Path) -> dict[str, Any]:
        config_path = Path(path)
        logger.info("ConfigController loading config file path=%s", config_path)
        if not config_path.exists():
            raise FileNotFoundError(f"Config file does not exist: {config_path}")

        with config_path.open("r", encoding="utf-8") as f:
            raw = json.load(f)

        prepared = self.prepare_config(raw)
        logger.info("ConfigController loaded and prepared config path=%s", config_path)
        return prepared

    def prepare_config(self, config: Mapping[str, Any]) -> dict[str, Any]:
        logger.info("ConfigController preparing config")
        prepared = copy.deepcopy(dict(config))

        self._validate_top_level(prepared)
        self._normalize_project_manager(prepared)
        self._normalize_execution_agents(prepared)
        self._normalize_index_engine(prepared)

        logger.info("ConfigController prepared config successfully")
        return prepared

    def _validate_top_level(self, config: dict[str, Any]) -> None:
        logger.debug("ConfigController validating top-level config sections")
        required_sections = ["repo_root", "project_manager"]
        for key in required_sections:
            if key not in config:
                raise ValueError(
                    f"Config is missing required top-level section '{key}'."
                )

        if not isinstance(config.get("project_manager"), dict):
            raise ValueError("Config field 'project_manager' must be an object.")

    def _normalize_project_manager(self, config: dict[str, Any]) -> None:
        logger.debug("ConfigController normalizing project_manager section")
        project_manager = _as_dict(config.setdefault("project_manager", {}))
        snapshot_dir = str(project_manager.get("snapshot_dir", "")).strip()
        if not snapshot_dir:
            raise ValueError("Config field 'project_manager.snapshot_dir' is required.")
        project_manager["snapshot_dir"] = snapshot_dir

        default_model = str(project_manager.get("default_model", "")).strip()
        if not default_model:
            raise ValueError(
                "Config field 'project_manager.default_model' is required."
            )

        self._normalize_agent_section(
            project_manager,
            agent_key="manager",
            default_model=default_model,
        )
        self._normalize_agent_section(
            project_manager,
            agent_key="context_management_agent",
            default_model=default_model,
        )

        if (
            "task_decomposition_agent" not in project_manager
            and "task_decompose_agent" in project_manager
        ):
            logger.info(
                "ConfigController normalizing alias task_decompose_agent -> task_decomposition_agent"
            )
            project_manager["task_decomposition_agent"] = project_manager.pop(
                "task_decompose_agent"
            )

        self._normalize_agent_section(
            project_manager,
            agent_key="task_decomposition_agent",
            default_model=default_model,
        )
        self._normalize_agent_section(
            project_manager,
            agent_key="task_management_agent",
            default_model=default_model,
        )

        decomposition_agent = _as_dict(
            project_manager.get("task_decomposition_agent", {})
        )
        layers = decomposition_agent.get("decomposition_layers")
        if not isinstance(layers, list) or not layers:
            raise ValueError(
                "Config field 'project_manager.task_decomposition_agent.decomposition_layers' must be a non-empty array."
            )

        logger.debug(
            "ConfigController normalizing %s decomposition layer(s)", len(layers)
        )
        for index, layer in enumerate(layers, start=1):
            if not isinstance(layer, dict):
                raise ValueError(
                    f"Decomposition layer at index {index} must be an object."
                )
            layer.setdefault("enabled", True)
            layer.setdefault("order", index)
            layer.setdefault("selection_rules", {})
            layer.setdefault("max_retries", 1)

    def _normalize_execution_agents(self, config: dict[str, Any]) -> None:
        logger.debug("ConfigController normalizing execution_agents section")
        execution_agents = _as_dict(config.get("execution_agents", {}))
        if not execution_agents:
            return

        default_model = str(execution_agents.get("default_model", "")).strip()
        if not default_model:
            raise ValueError(
                "Config field 'execution_agents.default_model' is required when 'execution_agents' exists."
            )

        for agent_key in ("code_execution_agent", "code_review_agent", "qa_agent"):
            if agent_key in execution_agents:
                self._normalize_agent_section(
                    execution_agents,
                    agent_key=agent_key,
                    default_model=default_model,
                )

    def _normalize_index_engine(self, config: dict[str, Any]) -> None:
        logger.debug("ConfigController normalizing index_engine section")
        index_engine = _as_dict(config.get("index_engine", {}))
        if not index_engine:
            return

        retrieval = _as_dict(index_engine.setdefault("retrieval", {}))
        retrieval.setdefault("top_k", 5)

        supported_languages = index_engine.get("supported_languages")
        if supported_languages is None:
            index_engine["supported_languages"] = []
        elif not isinstance(supported_languages, list):
            raise ValueError(
                "Config field 'index_engine.supported_languages' must be an array."
            )

    def _normalize_agent_section(
        self,
        parent_section: dict[str, Any],
        *,
        agent_key: str,
        default_model: str,
    ) -> None:
        logger.debug("ConfigController normalizing agent section key=%s", agent_key)
        agent_section = _as_dict(parent_section.get(agent_key, {}))
        if not agent_section:
            raise ValueError(f"Config field '{agent_key}' is required.")

        model = str(agent_section.get("model", "")).strip()
        agent_section["model"] = model or default_model

        system_instruction = agent_section.get("system_instruction", "")
        if isinstance(system_instruction, dict):
            raise ValueError(
                f"Config field '{agent_key}.system_instruction' must be a string, not object."
            )
        agent_section["system_instruction"] = str(system_instruction or "").strip()

        parent_section[agent_key] = agent_section

    def _normalize_index_engine(self, config: dict[str, Any]) -> None:
        logger.debug("ConfigController normalizing index_engine section")
        index_engine = _as_dict(config.get("index_engine", {}))
        if not index_engine:
            return

        if not str(config.get("repo_root", "")).strip():
            raise ValueError("Config field 'repo_root' is required.")

        snapshot_dir = str(index_engine.get("snapshot_dir", "")).strip()
        index_dir = str(index_engine.get("index_dir", "")).strip()

        if not snapshot_dir:
            raise ValueError("Config field 'index_engine.snapshot_dir' is required.")
        if not index_dir:
            raise ValueError("Config field 'index_engine.index_dir' is required.")

        index_engine["snapshot_dir"] = snapshot_dir
        index_engine["index_dir"] = index_dir

        retrieval = _as_dict(index_engine.setdefault("retrieval", {}))
        retrieval.setdefault("top_k", 5)

        supported_languages = index_engine.get("supported_languages")
        if supported_languages is None:
            index_engine["supported_languages"] = []
        elif not isinstance(supported_languages, list):
            raise ValueError(
                "Config field 'index_engine.supported_languages' must be an array."
            )

        config["index_engine"] = index_engine


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
