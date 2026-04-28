from __future__ import annotations

from copy import deepcopy
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


def _apply_openai_strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    def visit(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and isinstance(node.get("properties"), dict):
                props = node["properties"]
                node["required"] = list(props.keys())
                node["additionalProperties"] = False
                for child in props.values():
                    visit(child)
            if isinstance(node.get("items"), dict):
                visit(node["items"])
            for key in ("$defs", "definitions"):
                if isinstance(node.get(key), dict):
                    for child in node[key].values():
                        visit(child)
            for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
                if isinstance(node.get(key), list):
                    for child in node[key]:
                        visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)

    patched = deepcopy(schema)
    visit(patched)
    return patched


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    @classmethod
    def strict_json_schema(cls) -> dict[str, Any]:
        return _apply_openai_strict_schema(cls.model_json_schema())

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class ContractStrEnum(str, Enum):
    pass


class ScopeLevel(ContractStrEnum):
    SYSTEM = "system"
    FEATURE = "feature"
    MODULE = "module"
    FILE = "file"
    UNIT = "unit"

    @classmethod
    def parse(cls, value: "ScopeLevel | str") -> "ScopeLevel":
        return value if isinstance(value, cls) else cls(str(value).strip().lower())


SCOPE_ORDER: tuple[str, ...] = ("system", "feature", "module", "file", "unit")
NEXT_LOWER_SCOPE: dict[str, str | None] = {
    "system": "feature",
    "feature": "module",
    "module": "file",
    "file": "unit",
    "unit": None,
}


class TaskStatus(ContractStrEnum):
    PENDING = "pending"
    CONTEXT_READY = "context_ready"
    UNIT_READY = "unit_ready"
    NEEDS_DECOMPOSITION = "needs_decomposition"
    BLOCKED = "blocked"


class ContextItemType(ContractStrEnum):
    PROJECT = "project"
    MODULE = "module"
    FILE = "file"
    FUNCTION = "function"
    SYMBOL = "symbol"
    TEST = "test"
    DEPENDENCY = "dependency"
    SUMMARY = "summary"


class RetrievalScope(ContractStrEnum):
    PROJECT = "project"
    MODULE = "module"
    FILE = "file"
    FUNCTION = "function"
    AUTO = "auto"


class UnitRuleId(ContractStrEnum):
    ONE_CLEAR_TARGET = "one_clear_target"
    ONE_CLEAR_ACTION = "one_clear_action"
    BOUNDED_CODE_AREA = "bounded_code_area"
    CLEAR_INPUT_OUTPUT = "clear_input_output"
    CLEAR_COMPLETION_CONDITION = "clear_completion_condition"
    NO_UNRESOLVED_ARCHITECTURE = "no_unresolved_architecture"
    ONE_AGENT_NO_COORDINATION = "one_agent_no_coordination"


class TargetRef(ContractModel):
    type: str = ""
    name: str = ""
    path: str | None = None
    symbol: str | None = None


class RequestRecord(ContractModel):
    request_id: str
    raw_user_request: str
    user_selected_scope: ScopeLevel
    extra_context: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    status: str = "received"


class TaskNode(ContractModel):
    task_id: str
    parent_task_id: str | None = None
    scope: ScopeLevel
    task_description: str
    optimized_description: str = ""
    target: TargetRef = Field(default_factory=TargetRef)
    expected_output: str = ""
    dependencies: list[str] = Field(default_factory=list)
    status: TaskStatus = TaskStatus.PENDING
    depth: int = 0


class ContextRetrievalNeed(ContractModel):
    scope: RetrievalScope
    query: str
    reason: str
    priority: int = Field(default=1, ge=1)
    path: str | None = None
    object_id: str | None = None
    max_depth: int = Field(default=20, ge=1)
    include_inbound_usage: bool = True


class ContextRetrievalPlan(ContractModel):
    task_id: str
    task_description: str
    fixed_task_scope: ScopeLevel
    reasoning_summary: str
    needs: list[ContextRetrievalNeed] = Field(default_factory=list)


class ContextItem(ContractModel):
    type: ContextItemType
    source_id: str
    path: str | None = None
    symbol: str | None = None
    reason: str = ""
    content: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class ContextQualityReview(ContractModel):
    confidence: float = Field(ge=0, le=1)
    sufficient: bool
    missing_context: list[str] = Field(default_factory=list)
    retry_queries: list[str] = Field(default_factory=list)
    outside_scope_context_required: bool = False
    reasoning_summary: str = ""


class ContextPackage(ContractModel):
    task_id: str
    scope: ScopeLevel
    retrieval_plan: ContextRetrievalPlan
    context_items: list[ContextItem] = Field(default_factory=list)
    assembled_context: str = ""
    missing_context: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    sufficient: bool
    outside_scope_context_required: bool = False
    source: str = "context_management_agent"


class RequestOptimizationResult(ContractModel):
    optimized_request: str
    target: TargetRef
    domain: str = ""
    constraints: list[str] = Field(default_factory=list)
    expected_outcome: str = ""
    missing_information: list[str] = Field(default_factory=list)
    # hard guardrail: model may echo but must not change this.
    user_selected_scope: ScopeLevel


class UnitTaskCheckResult(ContractModel):
    task_id: str
    is_unit_task: bool
    needs_decomposition: bool
    blocked: bool
    failed_rules: list[UnitRuleId] = Field(default_factory=list)
    reason: str
    recommended_next_scope: ScopeLevel | None = None


class ChildTaskDraft(ContractModel):
    task_description: str
    scope: ScopeLevel
    expected_output: str = ""
    target: TargetRef = Field(default_factory=TargetRef)
    dependencies: list[str] = Field(default_factory=list)


class DecompositionResult(ContractModel):
    parent_task_id: str
    from_scope: ScopeLevel
    to_scope: ScopeLevel
    child_tasks: list[ChildTaskDraft] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ExecutionReadyTask(ContractModel):
    task_id: str
    instruction: str
    scope: Literal["unit"] = "unit"
    target: TargetRef
    expected_output: str
    dependencies: list[str] = Field(default_factory=list)
    context_task_id: str | None = None


class BlockedTask(ContractModel):
    task_id: str
    scope: ScopeLevel
    instruction: str
    reason: str
    missing_context: list[str] = Field(default_factory=list)


class FinalWorkflowResult(ContractModel):
    request_id: str
    original_request: str
    user_selected_scope: ScopeLevel
    optimized_request: str
    decomposition_tree: list[TaskNode] = Field(default_factory=list)
    final_unit_tasks: list[ExecutionReadyTask] = Field(default_factory=list)
    blocked_tasks: list[BlockedTask] = Field(default_factory=list)
    context_used: list[ContextPackage] = Field(default_factory=list)
    unit_task_rule_results: list[UnitTaskCheckResult] = Field(default_factory=list)
    confidence_notes: list[str] = Field(default_factory=list)
    status: str
