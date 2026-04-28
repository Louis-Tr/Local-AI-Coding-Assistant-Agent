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
    Config normalizer for project_manager_scoped.

    Keeps schemas in code, not config. Config only controls models, providers,
    simple behavior flags, index paths, placeholders, and instructions.
    """

    metadata: dict[str, Any] = field(default_factory=dict)

    def load_from_file(self, path: str | Path) -> dict[str, Any]:
        config_path = Path(path)
        if not config_path.exists():
            raise FileNotFoundError(f"Config file does not exist: {config_path}")
        with config_path.open("r", encoding="utf-8") as f:
            return self.prepare_config(json.load(f))

    def prepare_config(self, config: Mapping[str, Any]) -> dict[str, Any]:
        prepared = copy.deepcopy(dict(config))
        self._validate_top_level(prepared)
        self._normalize_index_engine(prepared)
        self._normalize_project_manager(prepared)
        return prepared

    def _validate_top_level(self, config: dict[str, Any]) -> None:
        if not str(config.get("repo_root", "")).strip():
            raise ValueError("Config field 'repo_root' is required.")
        if not isinstance(config.get("project_manager"), dict):
            raise ValueError("Config field 'project_manager' must be an object.")

    def _normalize_project_manager(self, config: dict[str, Any]) -> None:
        pm = _as_dict(config.setdefault("project_manager", {}))
        default_model = str(pm.get("default_model", "")).strip()
        if not default_model:
            raise ValueError(
                "Config field 'project_manager.default_model' is required."
            )
        pm["default_model"] = default_model

        if "task_decomposition_agent" not in pm and "task_decompose_agent" in pm:
            pm["task_decomposition_agent"] = pm.pop("task_decompose_agent")

        for key in (
            "manager",
            "context_management_agent",
            "task_decomposition_agent",
            "task_management_agent",
        ):
            self._normalize_pm_agent(pm, key, default_model)

        execution_agents = _as_dict(pm.get("execution_agents", {}))
        execution_agents.setdefault("default_model", default_model)
        for key in (
            "coding_execution_agent",
            "database_instruction_agent",
            "architecture_instruction_agent",
            "testing_execution_agent",
        ):
            raw = _as_dict(execution_agents.get(key, {}))
            raw["model"] = str(raw.get("model") or execution_agents["default_model"])
            raw["system_instruction"] = str(raw.get("system_instruction") or "")
            raw["enabled"] = bool(raw.get("enabled", True))
            execution_agents[key] = raw
        pm["execution_agents"] = execution_agents
        config["project_manager"] = pm

    def _normalize_pm_agent(
        self, pm: dict[str, Any], key: str, default_model: str
    ) -> None:
        raw = _as_dict(pm.get(key, {}))
        raw["model"] = str(raw.get("model") or default_model)
        raw["system_instruction"] = str(raw.get("system_instruction") or "")

        if key == "manager":
            raw["max_decomposition_depth"] = int(
                raw.get("max_decomposition_depth") or 8
            )
            raw["max_total_tasks"] = int(raw.get("max_total_tasks") or 64)
        elif key == "context_management_agent":
            raw["confidence_threshold"] = float(raw.get("confidence_threshold") or 0.8)
            raw["max_retries"] = int(raw.get("max_retries") or 2)

        pm[key] = raw

    def _normalize_index_engine(self, config: dict[str, Any]) -> None:
        index_engine = _as_dict(config.get("index_engine", {}))
        if not index_engine:
            return
        if not str(index_engine.get("snapshot_dir", "")).strip():
            raise ValueError("Config field 'index_engine.snapshot_dir' is required.")
        if not str(index_engine.get("index_dir", "")).strip():
            raise ValueError("Config field 'index_engine.index_dir' is required.")
        index_engine.setdefault("supported_languages", [])
        if not isinstance(index_engine["supported_languages"], list):
            raise ValueError(
                "Config field 'index_engine.supported_languages' must be an array."
            )
        retrieval = _as_dict(index_engine.setdefault("retrieval", {}))
        retrieval.setdefault("top_k", 5)
        index_engine["retrieval"] = retrieval
        config["index_engine"] = index_engine


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
