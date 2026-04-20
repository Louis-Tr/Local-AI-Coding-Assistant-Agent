from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Optional, Sequence

from LLM.client import LLMClient
from LLM.data_class import LLMTask
from common.data_class import Agent, AgentStatus, DepartmentType

logger = logging.getLogger(__name__)


class TaskDecompositionAgentStatus(str, Enum):
    IDLE = "idle"
    SELECTING_LAYER = "selecting_layer"
    DECOMPOSING = "decomposing"
    WAITING_FOR_INPUT = "waiting_for_input"
    BLOCKED = "blocked"


@dataclass(slots=True, frozen=True)
class LayerSelectionRules:
    classification_levels: tuple[str, ...] = ()
    change_scopes: tuple[str, ...] = ()
    architectural_impacts: tuple[str, ...] = ()
    decomposition_target_levels: tuple[str, ...] = ()
    target_types: tuple[str, ...] = ()
    require_unblocked: bool = True

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "LayerSelectionRules":
        return cls(
            classification_levels=_to_str_tuple(data.get("classification_levels")),
            change_scopes=_to_str_tuple(data.get("change_scopes")),
            architectural_impacts=_to_str_tuple(data.get("architectural_impacts")),
            decomposition_target_levels=_to_str_tuple(
                data.get("decomposition_target_levels")
            ),
            target_types=_to_str_tuple(data.get("target_types")),
            require_unblocked=bool(data.get("require_unblocked", True)),
        )


@dataclass(slots=True, frozen=True)
class DecompositionLayerConfig:
    name: str
    order: int
    enabled: bool
    produces_level: str
    system_instruction: str
    prompt_template: str
    response_schema: dict[str, Any]
    selection_rules: LayerSelectionRules = field(default_factory=LayerSelectionRules)
    max_retries: int = 1

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DecompositionLayerConfig":
        name = str(data.get("name", "")).strip()
        if not name:
            raise ValueError("Decomposition layer is missing required field 'name'.")

        prompt_template = str(data.get("prompt_template", "")).strip()
        if not prompt_template:
            raise ValueError(
                f"Decomposition layer '{name}' is missing 'prompt_template'."
            )

        response_schema = data.get("response_schema")
        if not isinstance(response_schema, dict) or not response_schema:
            raise ValueError(
                f"Decomposition layer '{name}' is missing valid 'response_schema'."
            )

        return cls(
            name=name,
            order=int(data.get("order", 0)),
            enabled=bool(data.get("enabled", True)),
            produces_level=str(data.get("produces_level", "")).strip() or "unknown",
            system_instruction=str(data.get("system_instruction", "")).strip(),
            prompt_template=prompt_template,
            response_schema=dict(response_schema),
            selection_rules=LayerSelectionRules.from_dict(
                _as_mapping(data.get("selection_rules"))
            ),
            max_retries=max(1, int(data.get("max_retries", 1))),
        )


@dataclass(slots=True, frozen=True)
class TaskDecompositionAgentConfig:
    model: str
    system_instruction: str
    strict_validation: bool
    allow_fallback: bool
    decomposition_layers: tuple[DecompositionLayerConfig, ...]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TaskDecompositionAgentConfig":
        model = str(data.get("model", "")).strip()
        if not model:
            raise ValueError(
                "task_decompose_agent config is missing required field 'model'."
            )

        layers_raw = data.get("decomposition_layers")
        if not isinstance(layers_raw, list) or not layers_raw:
            raise ValueError(
                "task_decompose_agent config must contain non-empty 'decomposition_layers'."
            )

        parsed_layers = [
            DecompositionLayerConfig.from_dict(_as_mapping(item)) for item in layers_raw
        ]
        enabled_layers = [layer for layer in parsed_layers if layer.enabled]
        if not enabled_layers:
            raise ValueError(
                "task_decompose_agent config must have at least one enabled decomposition layer."
            )

        names = [layer.name for layer in parsed_layers]
        if len(names) != len(set(names)):
            raise ValueError("decomposition_layers contains duplicate layer names.")

        return cls(
            model=model,
            system_instruction=str(data.get("system_instruction", "")).strip(),
            strict_validation=bool(data.get("strict_validation", True)),
            allow_fallback=bool(data.get("allow_fallback", False)),
            decomposition_layers=tuple(
                sorted(enabled_layers, key=lambda layer: layer.order)
            ),
        )


@dataclass(slots=True)
class TaskDecompositionAgent(Agent):
    department_type: DepartmentType = DepartmentType.PROJECT_MANAGER
    status: AgentStatus = AgentStatus.IDLE
    role: str = "task_decomposition_agent"
    llm_client: LLMClient | None = None
    model_name: str | None = None

    decomposition_status: TaskDecompositionAgentStatus = (
        TaskDecompositionAgentStatus.IDLE
    )
    agent_instruction: str = ""
    strict_validation: bool = True
    allow_fallback: bool = False
    layer_registry: dict[str, DecompositionLayerConfig] = field(default_factory=dict)
    ordered_layer_names: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def build_from_config(
        cls,
        *,
        config: Mapping[str, Any],
        llm_client: LLMClient | None,
        agent_id: str | None = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> "TaskDecompositionAgent":
        parsed_config = TaskDecompositionAgentConfig.from_dict(config)
        registry = {layer.name: layer for layer in parsed_config.decomposition_layers}

        return cls(
            id=agent_id,
            name="task_decomposition_agent",
            llm_client=llm_client,
            model_name=parsed_config.model,
            agent_instruction=parsed_config.system_instruction,
            strict_validation=parsed_config.strict_validation,
            allow_fallback=parsed_config.allow_fallback,
            layer_registry=registry,
            ordered_layer_names=tuple(
                layer.name for layer in parsed_config.decomposition_layers
            ),
            metadata=metadata or {},
        )

    def decompose(
        self,
        *,
        request: str,
        manager_output: Mapping[str, Any],
        extra_context: Optional[Mapping[str, Any]] = None,
    ) -> dict[str, Any]:
        """
        Execute one config-driven decomposition pass.

        Returns:
        {
            "selected_layer": "feature",
            "produces_level": "unit",
            "result": {... layer schema output ...},
            "source": "task_decomposition_agent"
        }
        """
        self.status = AgentStatus.WORKING
        self.decomposition_status = TaskDecompositionAgentStatus.SELECTING_LAYER

        blocked, stop_reason = self._precheck_manager_output(manager_output)
        if blocked:
            self.mark_blocked()
            return {
                "selected_layer": None,
                "produces_level": None,
                "result": None,
                "source": "task_decomposition_agent",
                "status": "blocked",
                "reason": stop_reason,
            }

        layer = self._select_layer(manager_output)
        if layer is None:
            self.wait_for_input()
            return {
                "selected_layer": None,
                "produces_level": None,
                "result": None,
                "source": "task_decomposition_agent",
                "status": "no_matching_layer",
                "reason": "No enabled decomposition layer matched the manager output.",
            }

        if self.llm_client is None:
            if not self.allow_fallback:
                self.mark_blocked()
                return {
                    "selected_layer": layer.name,
                    "produces_level": layer.produces_level,
                    "result": None,
                    "source": "task_decomposition_agent",
                    "status": "blocked",
                    "reason": "LLM client is not configured.",
                }
            return self._fallback_response(layer=layer, request=request)

        self.decomposition_status = TaskDecompositionAgentStatus.DECOMPOSING

        payload = self._build_prompt_payload(
            request=request,
            manager_output=manager_output,
            extra_context=extra_context,
        )
        llm_task = self._build_llm_task(layer=layer, payload=payload)

        last_error: Exception | None = None
        for attempt in range(1, layer.max_retries + 1):
            try:
                logger.info(
                    "TaskDecompositionAgent(%s) executing layer=%s attempt=%s",
                    self.id,
                    layer.name,
                    attempt,
                )
                result = self.llm_client.run_task(llm_task)
                parsed = result.parsed_json or {}
                self._validate_layer_output(layer=layer, output=parsed)

                self.reset()
                return {
                    "selected_layer": layer.name,
                    "produces_level": layer.produces_level,
                    "result": parsed,
                    "source": "task_decomposition_agent",
                    "status": "ok",
                    "llm_response": {
                        "content": result.response.content,
                        "model": result.response.model,
                        "provider": result.response.provider,
                        "parsed_json": parsed,
                    },
                }
            except Exception as exc:  # pragma: no cover - defensive branch
                last_error = exc
                logger.exception(
                    "TaskDecompositionAgent(%s) failed layer=%s attempt=%s",
                    self.id,
                    layer.name,
                    attempt,
                )

        if self.allow_fallback:
            return self._fallback_response(layer=layer, request=request)

        self.mark_blocked()
        return {
            "selected_layer": layer.name,
            "produces_level": layer.produces_level,
            "result": None,
            "source": "task_decomposition_agent",
            "status": "failed",
            "reason": str(last_error) if last_error else "Unknown decomposition error.",
        }

    def _precheck_manager_output(
        self, manager_output: Mapping[str, Any]
    ) -> tuple[bool, str | None]:
        missing_context = _as_mapping(manager_output.get("missing_context"))
        decision = _as_mapping(manager_output.get("decision"))

        if bool(missing_context.get("is_blocked", False)):
            return True, "Manager marked task as blocked due to missing context."

        return False, None

    def _select_layer(
        self, manager_output: Mapping[str, Any]
    ) -> DecompositionLayerConfig | None:
        for layer_name in self.ordered_layer_names:
            layer = self.layer_registry[layer_name]
            if self._layer_matches(layer=layer, manager_output=manager_output):
                return layer
        return None

    def _layer_matches(
        self, *, layer: DecompositionLayerConfig, manager_output: Mapping[str, Any]
    ) -> bool:
        rules = layer.selection_rules
        classification = _as_mapping(manager_output.get("classification"))
        scope = _as_mapping(manager_output.get("scope"))
        target = _as_mapping(manager_output.get("target"))
        missing_context = _as_mapping(manager_output.get("missing_context"))
        decision = _as_mapping(manager_output.get("decision"))

        comparisons: list[tuple[tuple[str, ...], str]] = [
            (rules.classification_levels, str(classification.get("level", "")).strip()),
            (rules.change_scopes, str(scope.get("change_scope", "")).strip()),
            (
                rules.architectural_impacts,
                str(scope.get("architectural_impact", "")).strip(),
            ),
            (
                rules.decomposition_target_levels,
                str(decision.get("decomposition_target_layer", "")).strip(),
            ),
            (rules.target_types, str(target.get("type", "")).strip()),
        ]

        for allowed_values, actual_value in comparisons:
            if allowed_values and actual_value not in allowed_values:
                return False

        return True

    def _build_prompt_payload(
        self,
        *,
        request: str,
        manager_output: Mapping[str, Any],
        extra_context: Optional[Mapping[str, Any]],
    ) -> dict[str, Any]:
        payload = {
            "request": request,
            "manager_output": manager_output,
        }
        if extra_context:
            payload["extra_context"] = dict(extra_context)
        return payload

    def _build_llm_task(
        self,
        *,
        layer: DecompositionLayerConfig,
        payload: Mapping[str, Any],
    ) -> LLMTask:
        system_context_parts = [
            part for part in [self.agent_instruction, layer.system_instruction] if part
        ]
        system_context = "\n\n".join(system_context_parts)
        task_prompt = self._render_prompt(layer.prompt_template, payload)

        return LLMTask(
            name=f"project_manager.task_decomposition.{layer.name}",
            system_context=system_context,
            task_prompt=task_prompt,
            response_schema=layer.response_schema,
            model=self.model_name,
            metadata={
                "expect_json": True,
                "decomposition_layer": layer.name,
            },
        )

    def _validate_layer_output(
        self,
        *,
        layer: DecompositionLayerConfig,
        output: Mapping[str, Any],
    ) -> None:
        if not isinstance(output, Mapping):
            raise ValueError(f"Layer '{layer.name}' returned non-object JSON output.")

        schema_required = layer.response_schema.get("required", [])
        if isinstance(schema_required, list):
            for key in schema_required:
                if key not in output:
                    raise ValueError(
                        f"Layer '{layer.name}' output missing required key '{key}'."
                    )

        if not self.strict_validation:
            return

        tasks = output.get("tasks")
        if tasks is not None and not isinstance(tasks, list):
            raise ValueError(
                f"Layer '{layer.name}' output field 'tasks' must be an array."
            )

        if isinstance(tasks, list):
            for index, task in enumerate(tasks, start=1):
                if not isinstance(task, Mapping):
                    raise ValueError(
                        f"Layer '{layer.name}' task at index {index} is not an object."
                    )
                if "id" in task and not str(task["id"]).strip():
                    raise ValueError(
                        f"Layer '{layer.name}' task at index {index} has empty 'id'."
                    )

    def _fallback_response(
        self, *, layer: DecompositionLayerConfig, request: str
    ) -> dict[str, Any]:
        fallback_result = {
            "decomposer_level": layer.name,
            "tasks": [
                {
                    "id": f"{layer.name[:1].upper()}1",
                    "instruction": f"Decompose or execute the request at layer '{layer.name}': {request}",
                    "target": {
                        "type": "module",
                        "name": "unknown",
                    },
                }
            ],
        }

        self.reset()
        return {
            "selected_layer": layer.name,
            "produces_level": layer.produces_level,
            "result": fallback_result,
            "source": "task_decomposition_agent",
            "status": "fallback",
        }

    @staticmethod
    def _render_prompt(template: str, payload: Mapping[str, Any]) -> str:
        return template.format(
            request=json.dumps(
                payload.get("request", ""), ensure_ascii=False, indent=2
            ),
            manager_output=json.dumps(
                payload.get("manager_output", {}), ensure_ascii=False, indent=2
            ),
            extra_context=json.dumps(
                payload.get("extra_context", {}), ensure_ascii=False, indent=2
            ),
            payload=json.dumps(payload, ensure_ascii=False, indent=2),
        )

    def wait_for_input(self) -> None:
        self.decomposition_status = TaskDecompositionAgentStatus.WAITING_FOR_INPUT
        self.status = AgentStatus.WAITING

    def mark_blocked(self) -> None:
        self.decomposition_status = TaskDecompositionAgentStatus.BLOCKED
        self.status = AgentStatus.BLOCKED

    def reset(self) -> None:
        self.decomposition_status = TaskDecompositionAgentStatus.IDLE
        self.status = AgentStatus.IDLE
        self.assigned_task_id = None


def _to_str_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        stripped = value.strip()
        return (stripped,) if stripped else ()
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        result = [str(item).strip() for item in value if str(item).strip()]
        return tuple(result)
    return ()


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}
