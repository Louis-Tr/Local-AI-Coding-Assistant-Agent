from __future__ import annotations

from copy import deepcopy
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def _apply_openai_strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    def visit(node: Any) -> None:
        if isinstance(node, dict):
            node.pop("default", None)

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

            for value in node.values():
                if isinstance(value, (dict, list)):
                    visit(value)
        elif isinstance(node, list):
            for child in node:
                visit(child)

    patched = deepcopy(schema)
    visit(patched)
    return patched


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @classmethod
    def strict_json_schema(cls) -> dict[str, Any]:
        return _apply_openai_strict_schema(cls.model_json_schema())

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class ContractStrEnum(str, Enum):
    pass


class TaskLevel(ContractStrEnum):
    SYSTEM = "system"
    FEATURE = "feature"
    UNIT = "unit"

    @classmethod
    def parse(cls, value: "TaskLevel | str") -> "TaskLevel":
        return value if isinstance(value, cls) else cls(str(value).strip().lower())


TASK_LEVEL_ORDER: tuple[str, ...] = (
    "system",
    "feature",
    "unit",
)

NEXT_LOWER_TASK_LEVEL: dict[str, str | None] = {
    "system": "feature",
    "feature": "unit",
    "unit": None,
}


class AppLayer(ContractStrEnum):
    FRONTEND = "frontend"
    BACKEND = "backend"
    DATABASE = "database"
    SHARED = "shared"
    TEST = "test"
    CONFIG = "config"
    INFRA = "infra"
    UNKNOWN = "unknown"


class TargetType(ContractStrEnum):
    PROJECT = "project"
    DIRECTORY = "directory"
    MODULE = "module"
    FILE = "file"
    SYMBOL = "symbol"

    ROUTE = "route"
    HANDLER = "handler"
    CONTROLLER = "controller"
    SERVICE = "service"
    REPOSITORY = "repository"
    QUERY = "query"
    MIDDLEWARE = "middleware"
    AUTH = "auth"
    PERMISSION = "permission"

    MODEL = "model"
    ENTITY = "entity"
    SCHEMA = "schema"
    VALIDATOR = "validator"
    DTO = "dto"
    TYPE = "type"

    COMPONENT = "component"
    PAGE = "page"
    SCREEN = "screen"
    HOOK = "hook"
    STATE = "state"
    STORE = "store"
    API_CLIENT = "api_client"
    FORM = "form"

    MIGRATION = "migration"
    TABLE = "table"
    INDEX = "index"
    CONSTRAINT = "constraint"
    SEED = "seed"

    TEST_CASE = "test_case"
    CONFIG = "config"
    REGISTRATION = "registration"
    PACKAGE = "package"

    JOB = "job"
    WORKER = "worker"
    EVENT = "event"
    WEBSOCKET = "websocket"
    UNKNOWN = "unknown"


class Operation(ContractStrEnum):
    CREATE = "create"
    MODIFY = "modify"
    DELETE = "delete"
    REGISTER = "register"
    VALIDATE = "validate"
    TEST = "test"
    INSPECT = "inspect"
    RENAME = "rename"
    MOVE = "move"
    REFACTOR = "refactor"
    NONE = "none"


class TaskStatus(ContractStrEnum):
    PENDING = "pending"
    CONTEXT_READY = "context_ready"
    NEEDS_DECOMPOSITION = "needs_decomposition"
    EXECUTION_READY = "execution_ready"
    GENERATED = "generated"
    BLOCKED = "blocked"


class CodeChangeOperation(ContractStrEnum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    NONE = "none"


class RetrievalScope(ContractStrEnum):
    PROJECT = "project"
    LAYER = "layer"
    MODULE = "module"
    FILE = "file"
    SYMBOL = "symbol"
    ROUTE = "route"
    SCHEMA = "schema"
    TABLE = "table"
    COMPONENT = "component"
    TEST = "test"
    CONFIG = "config"
    PACKAGE = "package"
    AUTO = "auto"


class ContextItemType(ContractStrEnum):
    PROJECT = "project"
    DIRECTORY = "directory"
    MODULE = "module"
    FILE = "file"
    SYMBOL = "symbol"

    ROUTE = "route"
    HANDLER = "handler"
    SERVICE = "service"
    REPOSITORY = "repository"
    SCHEMA = "schema"
    DTO = "dto"
    TYPE = "type"

    COMPONENT = "component"
    PAGE = "page"
    SCREEN = "screen"
    HOOK = "hook"
    STATE = "state"
    API_CLIENT = "api_client"

    MIGRATION = "migration"
    TABLE = "table"
    TEST = "test"
    CONFIG = "config"
    REGISTRATION = "registration"
    PACKAGE = "package"

    DEPENDENCY = "dependency"
    USAGE = "usage"
    SEARCH_RESULT = "search_result"
    SUMMARY = "summary"


class RouteDecision(ContractStrEnum):
    DECOMPOSE = "decompose"
    EXECUTE = "execute"
    BLOCK = "block"


class TargetRef(ContractModel):
    layer: AppLayer = AppLayer.UNKNOWN
    target_type: TargetType = TargetType.UNKNOWN
    operation: Operation = Operation.NONE

    name: str = ""
    path: str | None = None
    symbol: str | None = None

    route_method: str | None = None
    route_path: str | None = None

    schema_name: str | None = None
    table_name: str | None = None
    module_name: str | None = None
    package_name: str | None = None


class RequestRecord(ContractModel):
    request_id: str
    raw_user_request: str
    root_task_level: TaskLevel = TaskLevel.SYSTEM
    extra_context: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    status: str = "received"


class TaskNode(ContractModel):
    task_id: str
    parent_task_id: str | None = None
    local_id: str = ""
    depends_on_task_ids: list[str] = Field(default_factory=list)

    task_level: TaskLevel
    layer: AppLayer = AppLayer.UNKNOWN
    target_type: TargetType = TargetType.UNKNOWN
    operation: Operation = Operation.NONE

    task_description: str
    optimized_description: str = ""

    target: TargetRef = Field(default_factory=TargetRef)
    expected_output: str = ""

    dependencies: list[str] = Field(default_factory=list)
    input_contracts: list[str] = Field(default_factory=list)
    output_contracts: list[str] = Field(default_factory=list)

    files_to_edit: list[str] = Field(default_factory=list)
    files_to_create: list[str] = Field(default_factory=list)

    completion_checks: list[str] = Field(default_factory=list)

    status: TaskStatus = TaskStatus.PENDING
    depth: int = 0

    @property
    def effective_instruction(self) -> str:
        return self.optimized_description or self.task_description

    @property
    def is_atomic(self) -> bool:
        return self.task_level == TaskLevel.UNIT


class ContextRetrievalNeed(ContractModel):
    scope: RetrievalScope
    query: str
    reason: str
    priority: int = Field(default=1, ge=1)

    layer: AppLayer = AppLayer.UNKNOWN
    target_type: TargetType | None = None

    path: str | None = None
    symbol: str | None = None
    route_method: str | None = None
    route_path: str | None = None
    schema_name: str | None = None
    table_name: str | None = None
    package_name: str | None = None

    max_depth: int = Field(default=1, ge=0, le=5)
    include_dependencies: bool = True
    include_usages: bool = True


class ContextRetrievalPlan(ContractModel):
    task_id: str
    task_description: str
    task_level: TaskLevel

    reasoning_summary: str = ""

    target_layers: list[AppLayer] = Field(default_factory=list)
    target_types: list[TargetType] = Field(default_factory=list)
    target_operations: list[Operation] = Field(default_factory=list)

    target_paths: list[str] = Field(default_factory=list)
    target_symbols: list[str] = Field(default_factory=list)

    route_method: str | None = None
    route_path: str | None = None
    target_routes: list[str] = Field(default_factory=list)

    target_schemas: list[str] = Field(default_factory=list)
    target_tables: list[str] = Field(default_factory=list)
    target_packages: list[str] = Field(default_factory=list)

    include_dependencies: bool = True
    include_usages: bool = True
    dependency_depth: int = Field(default=1, ge=0, le=5)

    max_tokens: int = Field(default=8000, ge=1000)
    needs: list[ContextRetrievalNeed] = Field(default_factory=list)


class ContextItem(ContractModel):
    type: ContextItemType
    source_id: str

    layer: AppLayer = AppLayer.UNKNOWN
    target_type: TargetType | None = None

    path: str | None = None
    symbol: str | None = None
    route_method: str | None = None
    route_path: str | None = None
    schema_name: str | None = None
    table_name: str | None = None
    package_name: str | None = None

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
    context_id: str
    task_id: str
    task_level: TaskLevel

    retrieval_plan: ContextRetrievalPlan
    context_items: list[ContextItem] = Field(default_factory=list)

    assembled_context: str = ""
    missing_context: list[str] = Field(default_factory=list)

    confidence: float = Field(ge=0, le=1)
    sufficient: bool
    outside_scope_context_required: bool = False

    source: str = "context_management_agent"

class FeatureUnitTaskSpec(ContractModel):
    local_id: str
    purpose: str

    expected_level: Literal["unit"] = "unit"

    target_layer: AppLayer
    target_type: TargetType
    operation: Operation

    suggested_path: str | None = None
    suggested_symbol: str | None = None

    depends_on: list[str] = Field(default_factory=list)

    required: bool = True
    notes: list[str] = Field(default_factory=list)


class FeatureDecomposeInstruction(ContractModel):
    instruction_type: Literal["feature_decompose_instruction"] = "feature_decompose_instruction"

    max_unit_tasks: int = Field(ge=1, le=8)

    allowed_unit_boundaries: list[str]
    forbidden_unit_boundaries: list[str]

    required_unit_tasks: list[FeatureUnitTaskSpec]

    dependency_order: list[str]

    naming_conventions: list[str] = Field(default_factory=list)
    path_conventions: list[str] = Field(default_factory=list)

    optional_work_policy: list[str] = Field(default_factory=list)
    context_assumptions: list[str] = Field(default_factory=list)

    local_id_policy: str = (
        "Every unit task must include local_id and depends_on using sibling local_id values."
    )

class SystemFeatureTaskSpec(ContractModel):
    local_id: str
    purpose: str

    expected_level: Literal["feature"] = "feature"

    target_layers: list[AppLayer] = Field(default_factory=list)
    target_types: list[TargetType] = Field(default_factory=list)
    likely_operations: list[Operation] = Field(default_factory=list)

    module_boundary: str | None = None
    suggested_owner_area: str | None = None

    depends_on: list[str] = Field(default_factory=list)

    required: bool = True
    notes: list[str] = Field(default_factory=list)


class SystemDecomposeInstruction(ContractModel):
    instruction_type: Literal["system_decompose_instruction"] = "system_decompose_instruction"

    max_feature_tasks: int = Field(ge=1, le=8)

    allowed_feature_boundaries: list[str]
    forbidden_feature_boundaries: list[str]

    required_feature_tasks: list[SystemFeatureTaskSpec]

    dependency_order: list[str]

    architecture_constraints: list[str] = Field(default_factory=list)
    integration_contracts: list[str] = Field(default_factory=list)

    optional_work_policy: list[str] = Field(default_factory=list)
    context_assumptions: list[str] = Field(default_factory=list)

    local_id_policy: str = (
        "Every feature task must include local_id and depends_on using sibling local_id values."
    )

    unit_decomposition_policy: str = (
        "Do not create file-level/unit tasks here. Each child feature will be decomposed later."
    )

class RequestAnalysisResult(ContractModel):
    optimized_request: str
    inferred_task_level: TaskLevel

    affected_layers: list[AppLayer] = Field(default_factory=list)
    affected_target_types: list[TargetType] = Field(default_factory=list)
    likely_operations: list[Operation] = Field(default_factory=list)

    initial_target: TargetRef = Field(default_factory=TargetRef)

    next_artifact: Literal[
        "ready_to_execute_task",
        "feature_decompose_plan",
        "system_decompose_plan",
    ]

    feature_decompose_instruction: FeatureDecomposeInstruction | None = None
    system_decompose_instruction: SystemDecomposeInstruction | None = None

    assumptions: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    expected_outcome: str = ""
    missing_information: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    reasoning_summary: str = ""

    @model_validator(mode="after")
    def validate_next_artifact_instruction(self) -> "RequestAnalysisResult":
        if self.next_artifact == "ready_to_execute_task":
            if self.feature_decompose_instruction is not None:
                raise ValueError(
                    "ready_to_execute_task must not include feature_decompose_instruction."
                )
            if self.system_decompose_instruction is not None:
                raise ValueError(
                    "ready_to_execute_task must not include system_decompose_instruction."
                )

        elif self.next_artifact == "feature_decompose_plan":
            if self.feature_decompose_instruction is None:
                raise ValueError(
                    "feature_decompose_plan requires feature_decompose_instruction."
                )
            if self.system_decompose_instruction is not None:
                raise ValueError(
                    "feature_decompose_plan must not include system_decompose_instruction."
                )

        elif self.next_artifact == "system_decompose_plan":
            if self.system_decompose_instruction is None:
                raise ValueError(
                    "system_decompose_plan requires system_decompose_instruction."
                )
            if self.feature_decompose_instruction is not None:
                raise ValueError(
                    "system_decompose_plan must not include feature_decompose_instruction."
                )

        return self

class TaskReadinessReview(ContractModel):
    task_id: str
    is_execution_ready: bool
    needs_decomposition: bool
    blocked: bool
    confidence: float = Field(ge=0, le=1)
    recommended_next_task_level: TaskLevel | None = None
    missing_requirements: list[str] = Field(default_factory=list)
    reasoning_summary: str = ""


class ChildTaskDraft(ContractModel):
    local_id: str = ""
    depends_on: list[str] = Field(default_factory=list)
    task_description: str

    task_level: TaskLevel
    layer: AppLayer = AppLayer.UNKNOWN
    target_type: TargetType = TargetType.UNKNOWN
    operation: Operation = Operation.NONE

    expected_output: str = ""
    target: TargetRef = Field(default_factory=TargetRef)

    dependencies: list[str] = Field(default_factory=list)
    input_contracts: list[str] = Field(default_factory=list)
    output_contracts: list[str] = Field(default_factory=list)

    files_to_edit: list[str] = Field(default_factory=list)
    files_to_create: list[str] = Field(default_factory=list)

    completion_checks: list[str] = Field(default_factory=list)


class FeatureTaskDraft(ContractModel):
    local_id: str
    depends_on: list[str] = Field(default_factory=list)
    task_description: str
    task_level: Literal["feature"] = "feature"

    affected_layers: list[AppLayer] = Field(default_factory=list)
    target_type: TargetType = TargetType.UNKNOWN
    operation: Operation = Operation.NONE

    target: TargetRef = Field(default_factory=TargetRef)
    expected_output: str = ""

    dependencies: list[str] = Field(default_factory=list)
    input_contracts: list[str] = Field(default_factory=list)
    output_contracts: list[str] = Field(default_factory=list)

    acceptance_checks: list[str] = Field(default_factory=list)


class AtomicTaskDraft(ContractModel):
    local_id: str
    depends_on: list[str] = Field(default_factory=list)
    task_description: str
    task_level: Literal["unit"] = "unit"

    layer: AppLayer
    target_type: TargetType
    operation: Operation

    target: TargetRef = Field(default_factory=TargetRef)
    expected_output: str = ""

    dependencies: list[str] = Field(default_factory=list)
    input_contracts: list[str] = Field(default_factory=list)
    output_contracts: list[str] = Field(default_factory=list)

    files_to_edit: list[str] = Field(default_factory=list)
    files_to_create: list[str] = Field(default_factory=list)

    completion_checks: list[str] = Field(default_factory=list)


class SystemDecomposePlanResult(ContractModel):
    parent_task_id: str
    from_task_level: TaskLevel
    to_task_level: Literal["feature"] = "feature"

    ordered_feature_local_ids: list[str] = Field(default_factory=list)
    child_features: list[FeatureTaskDraft] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class FeatureDecomposePlanResult(ContractModel):
    parent_task_id: str
    from_task_level: TaskLevel
    to_task_level: Literal["unit"] = "unit"

    ordered_unit_local_ids: list[str] = Field(default_factory=list)
    atomic_tasks: list[AtomicTaskDraft] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class DecompositionResult(ContractModel):
    parent_task_id: str
    from_task_level: TaskLevel
    to_task_level: TaskLevel
    ordered_child_local_ids: list[str] = Field(default_factory=list)
    child_tasks: list[ChildTaskDraft] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ExecutionReadyTask(ContractModel):
    task_id: str
    task_level: Literal["unit"] = "unit"
    instruction: str

    layer: AppLayer
    target_type: TargetType
    operation: Operation

    target: TargetRef = Field(default_factory=TargetRef)
    expected_output: str = ""

    depends_on_task_ids: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    input_contracts: list[str] = Field(default_factory=list)
    output_contracts: list[str] = Field(default_factory=list)

    context_id: str | None = None

    files_to_edit: list[str] = Field(default_factory=list)
    files_to_create: list[str] = Field(default_factory=list)

    completion_checks: list[str] = Field(default_factory=list)


class BlockedTask(ContractModel):
    task_id: str
    task_level: TaskLevel

    layer: AppLayer = AppLayer.UNKNOWN
    target_type: TargetType | None = None
    operation: Operation | None = None

    instruction: str
    reason: str
    missing_context: list[str] = Field(default_factory=list)


class AtomicDependencyInfo(ContractModel):
    task_id: str
    depends_on_task_ids: list[str] = Field(default_factory=list)

    requires_files: list[str] = Field(default_factory=list)
    requires_exports: list[str] = Field(default_factory=list)

    produces_files: list[str] = Field(default_factory=list)
    produces_exports: list[str] = Field(default_factory=list)

    reason: str = ""


class AtomicBlockedReason(ContractModel):
    task_id: str
    reason: str


class AtomicDependencyPlan(ContractModel):
    ordered_task_ids: list[str] = Field(default_factory=list)
    dependencies: list[AtomicDependencyInfo] = Field(default_factory=list)

    blocked_task_ids: list[str] = Field(default_factory=list)
    blocked_reasons: list[AtomicBlockedReason] = Field(default_factory=list)

    notes: list[str] = Field(default_factory=list)

class CodeFileChange(ContractModel):
    path: str
    operation: CodeChangeOperation
    language: str = ""
    content: str = ""
    diff: str = ""
    explanation: str = ""


class CodingTaskResult(ContractModel):
    task_id: str
    status: Literal["generated", "blocked"]
    summary: str = ""
    changes: list[CodeFileChange] = Field(default_factory=list)
    verification_steps: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class TaskManagementResult(ContractModel):
    workflow_id: str
    status: str
    accepted_task_count: int = 0
    task_ids: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class FinalWorkflowResult(ContractModel):
    request_id: str
    workflow_id: str
    original_request: str

    root_task_level: TaskLevel
    optimized_request: str = ""

    decomposition_tree: list[TaskNode] = Field(default_factory=list)
    final_atomic_tasks: list[ExecutionReadyTask] = Field(default_factory=list)
    blocked_tasks: list[BlockedTask] = Field(default_factory=list)

    context_used: list[ContextPackage] = Field(default_factory=list)
    readiness_reviews: list[TaskReadinessReview] = Field(default_factory=list)
    dependency_plan: AtomicDependencyPlan | None = None

    task_management_result: TaskManagementResult | None = None
    generated_code_results: list[CodingTaskResult] = Field(default_factory=list)

    assumptions: list[str] = Field(default_factory=list)
    confidence_notes: list[str] = Field(default_factory=list)
    status: str
