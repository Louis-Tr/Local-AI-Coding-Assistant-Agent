from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

"""
Data models for project indexing and context retrieval.

Functional Requirements:
    - Represent project/file/symbol ownership using a containment tree.
    - Represent code relationships using dependency graphs.
    - Support symbol search, metadata search, full-text search, and optional semantic/vector search.
    - Support multi-level context retrieval: project, directory, module, file, class, function, route, schema.
    - Support deterministic indexing first; semantic metadata is optional.
    - Support incremental re-indexing with stable IDs and source hashes.

1. Containment Tree:
    Purpose:
        Represents hierarchical ownership.

    Examples:
        project -> directory
        directory -> file
        file -> class
        class -> method
        file -> function
        file -> route
        file -> schema

    Data:
        - IndexNode:
            Represents a project object such as project, directory, file, class, function, method, route, schema.
        - ContainmentEdge:
            Represents parent-child ownership between IndexNodes.

    Constraint:
        - Must be acyclic.
        - Used for scoped traversal and context boundaries.

2. Dependency Graph:
    Purpose:
        Represents code relationships that are not ownership.

    Examples:
        file -> imports -> file
        file -> imports -> external_package
        function -> calls -> function
        class -> inherits -> class
        function -> uses_schema -> schema
        route -> handles -> function

    Data:
        - DependencyEdge:
            Represents typed directed relationships between IndexNodes.

    Constraint:
        - May contain cycles.
        - Used for dependency lookup, impact analysis, and related-context retrieval.

3. Search Indexes:
    Purpose:
        Provides fast lookup over indexed nodes.

    Types:
        - symbol index
        - metadata index
        - full-text index
        - semantic/vector index

    Constraint:
        - Search indexes are derived data.
        - They should not replace the containment tree or dependency graph.

4. Context Units:
    Purpose:
        Represents final retrievable context for LLM agents.

    Data:
        - ContextUnit:
            Contains selected node IDs, file paths, source snippets, metadata, and token count.

    Constraint:
        - Built from containment tree, dependency graph, and search indexes.
        
5. Build and Interface Requirements

Build:
    - Provide a build controller that accepts:
        - repo_path: Path
        - storage_path: Path
    - Initialize SQLite storage, scanner, extractor, normalizer, and retrieval services.
    - Return an IndexSystemController for agent/user access.

Indexing Interface:
    - run_indexing(): automatically chooses fresh or incremental indexing.
    - rebuild_index(): forces full re-indexing.
    - get_index_status(): returns current index state, last run, file counts, and warnings.

Search Interface:
    - search_symbols(query, filters, limit)
    - search_metadata(key, value, filters, limit)
    - search_full_text(query, filters, limit)
    - search_semantic(query, filters, limit)
    - Search type must be explicitly controlled by caller.

Graph Interface:
    - get_containment_children(node_id)
    - get_containment_parent(node_id)
    - traverse_containment(node_id, depth)
    - get_dependencies(node_id, direction, edge_types, depth)
    - get_dependents(node_id, edge_types, depth)

Context Interface:
    - get_context_for_node(node_id)
    - get_context_for_file(file_path)
    - get_context_for_task(query, scope_level, max_tokens)
    - get_related_context(node_id, max_depth, max_tokens)

Storage Interface:
    - All persistent state is stored in SQLite under storage_path.
    - Scanner does not persist directly.
    - Repository layer owns all SQLite reads/writes.

"""


# ============================================================
# Supporting enums
# ============================================================


class NodeType(str, Enum):
    PROJECT = "project"
    DIRECTORY = "directory"
    FILE = "file"
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    VARIABLE = "variable"
    ROUTE = "route"
    SCHEMA = "schema"
    EXTERNAL_PACKAGE = "external_package"
    EXTERNAL_MODULE = "external_module"
    EXTERNAL_SYMBOL = "external_symbol"

class ContainmentType(str, Enum):
    CONTAINS = "contains"



class DependencyType(str, Enum):
    IMPORTS = "imports"
    EXPORTS = "exports"
    CALLS = "calls"
    REFERENCES = "references"
    INHERITS = "inherits"
    IMPLEMENTS = "implements"
    USES_SCHEMA = "uses_schema"
    ACCEPTS_SCHEMA = "accepts_schema"
    RETURNS_SCHEMA = "returns_schema"
    HANDLES = "handles"
    DEPENDS_ON_PACKAGE = "depends_on_package"


class SearchIndexType(str, Enum):
    SYMBOL = "symbol"
    METADATA = "metadata"
    FULL_TEXT = "full_text"
    SEMANTIC_VECTOR = "semantic_vector"


class ScopeLevel(str, Enum):
    PROJECT = "project"
    DIRECTORY = "directory"
    MODULE = "module"
    FILE = "file"
    CLASS = "class"
    FUNCTION = "function"
    ROUTE = "route"
    SCHEMA = "schema"
    UNIT = "unit"


# ============================================================
# Core graph models
# ============================================================

@dataclass(frozen=True, slots=True)
class IndexNode:
    """
    Represents one real indexed object in the project.

    Examples:
        project, directory, file, module, class, function, method,
        route, schema, external package, external symbol.

    This is the canonical object table. All edges and search indexes
    point back to IndexNode by node_id.
    """

    id: str

    # Classification
    node_type: NodeType          # project, directory, file, class, function, route, schema, external_package
    name: str               # display name
    qualified_name: str     # full symbol/module name, empty string if not applicable

    # Stable identity
    project_id: str
    stable_key: str         # deterministic key: project + path + qualified name

    # Source location
    language: str           # python, typescript, java, unknown
    file_path: str          # empty string for project/external package nodes
    start_line: int         # -1 if not applicable
    end_line: int           # -1 if not applicable
    start_col: int          # -1 if not applicable
    end_col: int            # -1 if not applicable

    # Change tracking
    source_hash: str        # hash of file/source chunk
    metadata_json: str      # SQLite-friendly JSON string

    created_at: int
    updated_at: int


@dataclass(frozen=True, slots=True)
class ContainmentEdge:
    """
    Represents ownership in the containment tree.

    Examples:
        project contains directory
        directory contains file
        file contains class
        class contains method
        file contains function

    This graph must be acyclic.
    """

    id: str
    project_id: str

    parent_node_id: str
    child_node_id: str

    edge_type: ContainmentType          # always "contains"
    position: int           # child order inside parent

    metadata_json: str

    created_at: int
    updated_at: int


@dataclass(frozen=True, slots=True)
class DependencyEdge:
    """
    Represents a typed code relationship between two nodes.

    Examples:
        file imports file
        file imports external package
        function calls function
        class inherits class
        function uses schema
        route handles function

    This graph may contain cycles.
    """

    id: str
    project_id: str

    source_node_id: str
    target_node_id: str

    dependency_type: DependencyType    # imports, calls, references, inherits, uses_schema, handles, returns_schema

    # Evidence
    evidence_file_path: str
    evidence_start_line: int
    evidence_end_line: int
    evidence_text: str

    metadata_json: str

    created_at: int
    updated_at: int





# ============================================================
# Search index models
# ============================================================

@dataclass(frozen=True, slots=True)
class SymbolIndex:
    """
    Exact symbol lookup table.

    Used for:
        - find function by name
        - find class by qualified name
        - go to definition
        - symbol autocomplete

    This supports deterministic symbol search.
    """

    id: str
    project_id: str
    node_id: str

    symbol_name: str        # createUser
    qualified_name: str     # backend.user.service.createUser
    symbol_type: str        # function, class, method, route, schema
    language: str

    file_path: str
    start_line: int
    end_line: int

    normalized_name: str    # lowercase/search-friendly form

    created_at: int
    updated_at: int


@dataclass(frozen=True, slots=True)
class MetadataIndex:
    """
    Structured key/value lookup table.

    Used for:
        - find all routes with method=POST
        - find all files in module=backend
        - find all schemas with name=UserCreate
        - filter by framework, layer, domain, package, tag

    This supports deterministic metadata search.
    """

    id: str
    project_id: str
    node_id: str

    key: str                # route.method, module, framework, layer
    value: str              # POST, backend, fastify, service
    value_type: str         # string, number, boolean, json

    created_at: int
    updated_at: int


@dataclass(frozen=True, slots=True)
class FullTextIndex:
    """
    Keyword/full-text search table.

    Used for:
        - search code text
        - search comments
        - search docs
        - search generated summaries

    In SQLite, this should also be mirrored into an FTS5 virtual table.
    """

    id: str
    project_id: str
    node_id: str

    title: str              # short searchable label
    body: str               # large searchable text
    content_type: str       # code, comment, docstring, summary, markdown

    source_hash: str

    created_at: int
    updated_at: int


@dataclass(frozen=True, slots=True)
class VectorIndex:
    """
    Semantic/vector search table.

    Used for:
        - search by meaning
        - find related code
        - find feature-relevant files
        - retrieve approximate context

    This is optional derived data. It must point back to an IndexNode.
    """

    id: str
    project_id: str
    node_id: str

    embedding_model: str
    embedding_dimension: int

    embedding_ref: str      # external vector store key, or local blob key
    embedding_json: str     # portable fallback for SQLite-only storage

    source_text_hash: str
    source_text_preview: str

    created_at: int
    updated_at: int


# ============================================================
# SQLite schema
# ============================================================

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

-- ============================================================
-- IndexNode
-- ============================================================

CREATE TABLE IF NOT EXISTS index_nodes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    stable_key TEXT NOT NULL,

    node_type TEXT NOT NULL CHECK (
        node_type IN (
            'project',
            'directory',
            'file',
            'module',
            'class',
            'function',
            'method',
            'variable',
            'route',
            'schema',
            'external_package',
            'external_module',
            'external_symbol'
        )
    ),

    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,

    language TEXT NOT NULL,
    file_path TEXT NOT NULL,

    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    start_col INTEGER NOT NULL,
    end_col INTEGER NOT NULL,

    source_hash TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',

    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,

    UNIQUE(project_id, stable_key)
);


-- ============================================================
-- ContainmentEdge
-- ============================================================

CREATE TABLE IF NOT EXISTS containment_edges (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,

    parent_node_id TEXT NOT NULL,
    child_node_id TEXT NOT NULL,

    edge_type TEXT NOT NULL CHECK (edge_type = 'contains'),
    position INTEGER NOT NULL DEFAULT 0,

    metadata_json TEXT NOT NULL DEFAULT '{}',

    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,

    FOREIGN KEY(parent_node_id)
        REFERENCES index_nodes(id)
        ON DELETE CASCADE,

    FOREIGN KEY(child_node_id)
        REFERENCES index_nodes(id)
        ON DELETE CASCADE,

    UNIQUE(project_id, parent_node_id, child_node_id)
);


-- ============================================================
-- DependencyEdge
-- ============================================================

CREATE TABLE IF NOT EXISTS dependency_edges (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,

    source_node_id TEXT NOT NULL,
    target_node_id TEXT NOT NULL,

    dependency_type TEXT NOT NULL CHECK (
        dependency_type IN (
            'imports',
            'exports',
            'calls',
            'references',
            'inherits',
            'implements',
            'uses_schema',
            'accepts_schema',
            'returns_schema',
            'handles',
            'depends_on_package'
        )
    ),

    evidence_file_path TEXT NOT NULL,
    evidence_start_line INTEGER NOT NULL,
    evidence_end_line INTEGER NOT NULL,
    evidence_text TEXT NOT NULL,

    metadata_json TEXT NOT NULL DEFAULT '{}',

    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,

    FOREIGN KEY(source_node_id)
        REFERENCES index_nodes(id)
        ON DELETE CASCADE,

    FOREIGN KEY(target_node_id)
        REFERENCES index_nodes(id)
        ON DELETE CASCADE
);


-- ============================================================
-- Performance indexes
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_nodes_project_type
ON index_nodes(project_id, node_type);

CREATE INDEX IF NOT EXISTS idx_nodes_project_file
ON index_nodes(project_id, file_path);

CREATE INDEX IF NOT EXISTS idx_nodes_project_qualified_name
ON index_nodes(project_id, qualified_name);

CREATE INDEX IF NOT EXISTS idx_nodes_project_name
ON index_nodes(project_id, name);

CREATE INDEX IF NOT EXISTS idx_containment_parent
ON containment_edges(project_id, parent_node_id);

CREATE INDEX IF NOT EXISTS idx_containment_child
ON containment_edges(project_id, child_node_id);

CREATE INDEX IF NOT EXISTS idx_dependency_source
ON dependency_edges(project_id, source_node_id, dependency_type);

CREATE INDEX IF NOT EXISTS idx_dependency_target
ON dependency_edges(project_id, target_node_id, dependency_type);

CREATE INDEX IF NOT EXISTS idx_dependency_type
ON dependency_edges(project_id, dependency_type);
"""
