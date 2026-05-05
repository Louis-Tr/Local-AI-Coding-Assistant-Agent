from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Mapping

from .config_controller import ConfigController
from project_manager.factory import (
    ScopedProjectManagerController,
    build_scoped_project_manager,
)

logger = logging.getLogger(__name__)


class BuildController:
    @classmethod
    def build_pipeline_from_file(
        cls,
        *,
        config_path: str | Path,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        project_config = ConfigController().load_from_file(config_path)
        return cls.build_pipeline(
            project_config=project_config,
            metadata=metadata,
        )

    @classmethod
    def build_pipeline(
        cls,
        *,
        project_config: Any,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        controller = cls.build_project_manager_controller(
            project_config=project_config,
            metadata=metadata,
        )

        return {
            "config": project_config,
            "project_manager_controller": controller,
            "manager_agent": controller.manager_agent,
            "context_agent": controller.context_agent,
            "task_decomposition_agent": controller.task_decomposition_agent,
            "task_management_agent": controller.task_management_agent,
            "coding_agent": controller.coding_agent,
        }

    @classmethod
    def build_project_manager_controller(
        cls,
        *,
        project_config: Any,
        metadata: Mapping[str, Any] | None = None,
    ) -> ScopedProjectManagerController:
        return build_scoped_project_manager(
            project_config=project_config,
            metadata=metadata,
        )