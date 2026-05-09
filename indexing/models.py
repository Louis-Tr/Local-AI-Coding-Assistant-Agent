from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Literal


class StrEnum(str, Enum):
    @classmethod
    def values(cls) -> list[str]:
        return [item.value for item in cls]

    @classmethod
    def parse(cls, value: str | "StrEnum") -> "StrEnum":
        return value if isinstance(value, cls) else cls(str(value).strip().lower())


class TaskLevel(StrEnum):
    REQUEST = "request"
    FEATURE = "feature"
    CHANGE_SET = "change_set"
    ATOMIC_CHANGE = "atomic_change"


TASK_LEVEL_ORDER: tuple[str, ...] = (
    "request",
    "feature",
    "change_set",
    "atomic_change",
)

NEXT_LOWER_TASK_LEVEL: dict[str, str | None] = {
    "request": "feature",
    "feature": "change_set",
    "change_set": "atomic_change",
    "atomic_change": None,
}


class AppLayer(StrEnum):
    FRONTEND = "frontend"
    BACKEND = "backend"
    DATABASE = "database"
    SHARED = "shared"
    TEST = "test"
    CONFIG = "config"
    INFRA = "infra"
    UNKNOWN = "unknown"


class TargetType(StrEnum):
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


class Operation(StrEnum):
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


class NodeKind(StrEnum):
    PROJECT = "project"
    DIRECTORY = "directory"
    MODULE = "module"
    FILE = "file"
    SYMBOL = "symbol"
    FUNCTION = "function"
    METHOD = "method"
    CLASS = "class"
    TYPE = "type"
    SCHEMA = "schema"
    DTO = "dto"
    ROUTE = "route"
    REGISTRATION = "registration"
    TABLE = "table"
    CONFIG = "config"
    EXTERNAL_PACKAGE = "external_package"
    UNKNOWN = "unknown"


class EdgeType(StrEnum):
    CONTAINS = "contains"
    IMPORTS = "imports"
    CALLS = "calls"
    INHERITS = "inherits"
    USES_SCHEMA = "uses_schema"
    HANDLES = "handles"
    REGISTERS = "registers"
    REFERENCES = "references"
    DEPENDS_ON = "depends_on"
    USES_TABLE = "uses_table"
    DEFINES_TABLE = "defines_table"
    PACKAGE_DEP = "package_dependency"


@dataclass(slots=True)
class IndexingConfig:
    repo_path: Path
    storage_path: Path
    db_name: str = "index.sqlite3"
    include_extensions: set[str] = field(
        default_factory=lambda: {
            ".py",
            ".js",
            ".jsx",
            ".ts",
            ".tsx",
            ".mjs",
            ".cjs",
            ".mts",
            ".cts",
            ".java",
            ".go",
            ".rs",
            ".cs",
            ".php",
            ".rb",
            ".kt",
            ".swift",
            ".sql",
            ".prisma",
            ".graphql",
            ".gql",
            ".json",
            ".yaml",
            ".yml",
            ".toml",
            ".md",
        }
    )
    include_filenames: set[str] = field(
        default_factory=lambda: {
            "Dockerfile",
            "docker-compose.yml",
            "docker-compose.yaml",
            ".env.example",
            ".env.sample",
        }
    )
    ignore_dirs: set[str] = field(
        default_factory=lambda: {
            ".git",
            ".idea",
            ".vscode",
            "__pycache__",
            "node_modules",
            ".venv",
            "venv",
            "dist",
            "build",
            "coverage",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            ".next",
            ".expo",
            ".turbo",
            ".cache",
        }
    )
    max_file_bytes: int = 1_000_000

    @property
    def db_path(self) -> Path:
        return self.storage_path / self.db_name


@dataclass(slots=True)
class BuildReport:
    run_id: int
    run_type: str
    status: str
    scanned_files: int
    indexed_files: int
    changed_files: int
    deleted_files: int
    nodes: int
    containment_edges: int
    dependency_edges: int
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class IndexStatus:
    has_index: bool
    repo_path: str
    db_path: str
    last_run_id: int | None
    last_run_type: str | None
    last_status: str | None
    last_completed_at: str | None
    scanned_files: int
    indexed_files: int
    changed_files: int
    deleted_files: int
    node_counts: dict[str, int]
    edge_counts: dict[str, int]
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class IndexNode:
    id: int | None
    stable_id: str
    kind: str
    name: str
    qualified_name: str

    path: str | None = None
    language: str | None = None

    layer: str = AppLayer.UNKNOWN.value
    target_type: str = TargetType.UNKNOWN.value
    operation: str = Operation.NONE.value

    parent_stable_id: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    source_hash: str | None = None

    route_method: str | None = None
    route_path: str | None = None
    schema_name: str | None = None
    table_name: str | None = None
    package_name: str | None = None
    module_name: str | None = None

    metadata: dict[str, Any] = field(default_factory=dict)
    text: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DependencyEdge:
    source_stable_id: str
    target_stable_id: str
    edge_type: str
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FileRecord:
    path: str
    language: str
    source_hash: str
    size_bytes: int
    mtime_ns: int
    layer: str
    target_type: str


@dataclass(slots=True)
class SearchResult:
    node: IndexNode
    score: float = 1.0
    match_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": self.node.to_dict(),
            "score": self.score,
            "match_reason": self.match_reason,
        }


@dataclass(slots=True)
class NodeRef:
    stable_id: str | None = None
    path: str | None = None
    name: str | None = None
    kind: str | None = None
    layer: str | None = None
    target_type: str | None = None
    route_method: str | None = None
    route_path: str | None = None
    schema_name: str | None = None
    table_name: str | None = None


@dataclass(slots=True)
class ContextUnit:
    node: IndexNode
    file_path: str | None
    source_snippet: str
    metadata: dict[str, Any]
    token_count: int
    included_reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ContextRetrievalRequest:
    task_description: str
    task_level: str = TaskLevel.REQUEST.value

    layers: list[str] = field(default_factory=list)
    target_types: list[str] = field(default_factory=list)
    operations: list[str] = field(default_factory=list)

    target_paths: list[str] = field(default_factory=list)
    target_symbols: list[str] = field(default_factory=list)

    route_method: str | None = None
    route_path: str | None = None
    target_routes: list[str] = field(default_factory=list)

    target_schemas: list[str] = field(default_factory=list)
    target_tables: list[str] = field(default_factory=list)
    target_packages: list[str] = field(default_factory=list)

    include_dependencies: bool = True
    include_usages: bool = True
    dependency_depth: int = 1
    max_tokens: int = 8000


@dataclass(slots=True)
class ContextRetrievalResult:
    request: ContextRetrievalRequest
    units: list[ContextUnit]
    nodes: list[IndexNode]
    dependency_edges: list[DependencyEdge]
    total_tokens: int
    missing: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "request": asdict(self.request),
            "units": [unit.to_dict() for unit in self.units],
            "nodes": [node.to_dict() for node in self.nodes],
            "dependency_edges": [edge.to_dict() for edge in self.dependency_edges],
            "total_tokens": self.total_tokens,
            "missing": self.missing,
            "warnings": self.warnings,
        }
