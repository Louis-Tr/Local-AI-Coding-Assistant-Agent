from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Literal, Any


# =========================
# Shared literals
# =========================

EntityKind = Literal[
    "project",
    "module",
    "service",
    "function",
    "contract",
    "data_model",
    "flow",
    "dependency_rule",
    "infrastructure",
]

ContractType = Literal[
    "rest_api",
    "websocket",
    "event",
    "queue_job",
    "rpc",
    "internal_interface",
]

DataModelType = Literal[
    "entity",
    "dto",
    "table",
    "enum",
    "schema",
    "shared_type",
]

FlowStepType = Literal[
    "call",
    "read",
    "write",
    "validate",
    "transform",
    "publish",
    "subscribe",
    "authenticate",
    "authorize",
    "render",
    "store",
    "return",
]

InfraType = Literal[
    "server",
    "database",
    "storage",
    "cdn",
    "auth_provider",
    "queue",
    "worker",
    "gateway",
    "proxy",
    "pipeline",
    "container",
    "dns",
    "other",
]


# =========================
# Base mixin
# =========================

@dataclass
class BaseContext:
    name: str
    description: str = ""
    tags: list[str] = field(default_factory=list)
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# =========================
# Function
# =========================

@dataclass
class FunctionContext(BaseContext):
    purpose: str = ""
    inputs: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    side_effects: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    error_cases: list[str] = field(default_factory=list)

    @property
    def kind(self) -> EntityKind:
        return "function"


# =========================
# Service
# =========================

@dataclass
class ServiceContext(BaseContext):
    purpose: str = ""
    responsibilities: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    contracts: list[str] = field(default_factory=list)
    data_models: list[str] = field(default_factory=list)
    functions: list[FunctionContext] = field(default_factory=list)
    communicates_with_modules: list[str] = field(default_factory=list)

    @property
    def kind(self) -> EntityKind:
        return "service"

    def add_function(self, fn: FunctionContext) -> None:
        self.functions.append(fn)


# =========================
# Module
# =========================

@dataclass
class ModuleContext(BaseContext):
    purpose: str = ""
    responsibilities: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    exposed_interfaces: list[str] = field(default_factory=list)
    owned_data: list[str] = field(default_factory=list)
    services: list[ServiceContext] = field(default_factory=list)

    @property
    def kind(self) -> EntityKind:
        return "module"

    def add_service(self, service: ServiceContext) -> None:
        self.services.append(service)


# =========================
# Contract
# =========================

@dataclass
class ContractField:
    name: str
    field_type: str
    required: bool = True
    description: str = ""


@dataclass
class ContractContext(BaseContext):
    contract_type: ContractType = "rest_api"
    owner_module: str = ""
    owner_service: str | None = None

    path_or_topic: str = ""
    method: str | None = None

    input_fields: list[ContractField] = field(default_factory=list)
    output_fields: list[ContractField] = field(default_factory=list)

    auth_required: bool = False
    error_responses: list[str] = field(default_factory=list)
    side_effects: list[str] = field(default_factory=list)

    @property
    def kind(self) -> EntityKind:
        return "contract"


# =========================
# Data model
# =========================

@dataclass
class DataField:
    name: str
    field_type: str
    nullable: bool = False
    default: str | None = None
    description: str = ""


@dataclass
class DataModelContext(BaseContext):
    model_type: DataModelType = "entity"
    owner_module: str = ""
    fields: list[DataField] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    relations: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    used_by_services: list[str] = field(default_factory=list)

    @property
    def kind(self) -> EntityKind:
        return "data_model"


# =========================
# Flow
# =========================

@dataclass
class FlowStep:
    step_no: int
    actor: str
    action: str
    step_type: FlowStepType = "call"
    source: str | None = None
    target: str | None = None
    input: str | None = None
    output: str | None = None
    notes: str | None = None


@dataclass
class FlowContext(BaseContext):
    goal: str = ""
    trigger: str = ""
    preconditions: list[str] = field(default_factory=list)
    postconditions: list[str] = field(default_factory=list)
    steps: list[FlowStep] = field(default_factory=list)
    involved_modules: list[str] = field(default_factory=list)
    involved_services: list[str] = field(default_factory=list)
    involved_contracts: list[str] = field(default_factory=list)
    involved_data_models: list[str] = field(default_factory=list)

    @property
    def kind(self) -> EntityKind:
        return "flow"

    def add_step(self, step: FlowStep) -> None:
        self.steps.append(step)


# =========================
# Dependency rule
# =========================

@dataclass
class DependencyRuleContext(BaseContext):
    source: str = ""
    target: str = ""
    allowed: bool = True
    reason: str = ""

    @property
    def kind(self) -> EntityKind:
        return "dependency_rule"


# =========================
# Infrastructure
# =========================

@dataclass
class InfrastructureContext(BaseContext):
    infra_type: InfraType = "other"
    provider: str = ""
    environment: str = ""
    owned_by_module: str | None = None
    responsibilities: list[str] = field(default_factory=list)
    connects_to: list[str] = field(default_factory=list)
    deployment_notes: list[str] = field(default_factory=list)

    @property
    def kind(self) -> EntityKind:
        return "infrastructure"


# =========================
# Project root
# =========================

@dataclass
class ProjectContext(BaseContext):
    modules: list[ModuleContext] = field(default_factory=list)
    contracts: list[ContractContext] = field(default_factory=list)
    data_models: list[DataModelContext] = field(default_factory=list)
    flows: list[FlowContext] = field(default_factory=list)
    dependency_rules: list[DependencyRuleContext] = field(default_factory=list)
    infrastructure: list[InfrastructureContext] = field(default_factory=list)
    global_types: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)

    @property
    def kind(self) -> EntityKind:
        return "project"

    def add_module(self, module: ModuleContext) -> None:
        self.modules.append(module)

    def add_contract(self, contract: ContractContext) -> None:
        self.contracts.append(contract)

    def add_data_model(self, model: DataModelContext) -> None:
        self.data_models.append(model)

    def add_flow(self, flow: FlowContext) -> None:
        self.flows.append(flow)

    def add_dependency_rule(self, rule: DependencyRuleContext) -> None:
        self.dependency_rules.append(rule)

    def add_infrastructure(self, infra: InfrastructureContext) -> None:
        self.infrastructure.append(infra)

# =========================
# Source models
# =========================

@dataclass
class SourceFile:
    path: str
    content: str


@dataclass
class ExtractionSource:
    project_name: str
    description: str = ""
    user_input: str = ""
    files: list[SourceFile] = field(default_factory=list)


# =========================
# Lightweight extracted notes
# =========================

@dataclass
class FileNote:
    path: str
    extension: str
    top_level_dir: str
    filename: str
    imports: list[str] = field(default_factory=list)
    functions: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    definitions: list[str] = field(default_factory=list)
    config_markers: list[str] = field(default_factory=list)
    tech_markers: list[str] = field(default_factory=list)
    summary: str = ""


@dataclass
class ProjectNotes:
    project_name: str
    file_notes: list[FileNote] = field(default_factory=list)

    def top_level_dirs(self) -> list[str]:
        return sorted({note.top_level_dir for note in self.file_notes if note.top_level_dir})

    def files_for_top_level_dir(self, top_level_dir: str) -> list[FileNote]:
        target = top_level_dir.lower()
        return [note for note in self.file_notes if note.top_level_dir.lower() == target]

