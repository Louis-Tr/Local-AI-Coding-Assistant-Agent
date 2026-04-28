-- project_index_schema.sql
-- SQLite schema for deterministic-first source-code project indexing.
-- Core relationships are exact/verifiable code facts.
-- AI/user descriptions are stored separately as optional metadata.

PRAGMA foreign_keys = ON;

-- ============================================================
-- 1. Projects and indexing runs
-- ============================================================

CREATE TABLE IF NOT EXISTS projects (
  project_id TEXT PRIMARY KEY,
  root_path TEXT NOT NULL,
  name TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS index_runs (
  run_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,

  run_type TEXT NOT NULL CHECK (run_type IN ('full', 'incremental')),
  status TEXT NOT NULL CHECK (status IN ('running', 'success', 'failed')),

  started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  finished_at TEXT,

  scanned_files INTEGER NOT NULL DEFAULT 0,
  extracted_files INTEGER NOT NULL DEFAULT 0,
  deleted_files INTEGER NOT NULL DEFAULT 0,
  warnings_count INTEGER NOT NULL DEFAULT 0,

  FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_index_runs_project
ON index_runs(project_id, started_at DESC);


-- ============================================================
-- 2. Exact filesystem tree
-- ============================================================

CREATE TABLE IF NOT EXISTS fs_nodes (
  fs_node_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,

  parent_fs_node_id TEXT,

  node_type TEXT NOT NULL CHECK (node_type IN ('directory', 'file')),
  name TEXT NOT NULL,
  path TEXT NOT NULL,
  absolute_path TEXT,

  language TEXT,
  extension TEXT,
  file_role TEXT, -- heuristic metadata only; not deterministic graph truth

  size_bytes INTEGER,
  content_hash TEXT,
  last_modified_ms INTEGER,

  is_indexed INTEGER NOT NULL DEFAULT 1 CHECK (is_indexed IN (0, 1)),
  is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),

  created_run_id TEXT,
  updated_run_id TEXT,

  FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE,
  FOREIGN KEY (parent_fs_node_id) REFERENCES fs_nodes(fs_node_id) ON DELETE CASCADE,
  FOREIGN KEY (created_run_id) REFERENCES index_runs(run_id) ON DELETE SET NULL,
  FOREIGN KEY (updated_run_id) REFERENCES index_runs(run_id) ON DELETE SET NULL,

  UNIQUE(project_id, path)
);

CREATE INDEX IF NOT EXISTS idx_fs_nodes_project_parent
ON fs_nodes(project_id, parent_fs_node_id);

CREATE INDEX IF NOT EXISTS idx_fs_nodes_project_path
ON fs_nodes(project_id, path);

CREATE INDEX IF NOT EXISTS idx_fs_nodes_project_type
ON fs_nodes(project_id, node_type);

CREATE INDEX IF NOT EXISTS idx_fs_nodes_hash
ON fs_nodes(project_id, content_hash);


-- ============================================================
-- 3. Unified code object registry
-- ============================================================

CREATE TABLE IF NOT EXISTS code_objects (
  object_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,

  object_type TEXT NOT NULL CHECK (
    object_type IN (
      'project',
      'module',
      'directory',
      'file',
      'entity',
      'function',
      'method',
      'schema',
      'route',
      'component',
      'external_package',
      'external_symbol'
    )
  ),

  name TEXT NOT NULL,
  qualified_name TEXT,
  stable_key TEXT NOT NULL,

  language TEXT,
  fs_node_id TEXT,

  start_line INTEGER,
  end_line INTEGER,
  start_col INTEGER,
  end_col INTEGER,

  visibility TEXT CHECK (
    visibility IS NULL OR visibility IN (
      'public',
      'private',
      'protected',
      'internal',
      'unknown'
    )
  ),

  is_exported INTEGER NOT NULL DEFAULT 0 CHECK (is_exported IN (0, 1)),
  is_external INTEGER NOT NULL DEFAULT 0 CHECK (is_external IN (0, 1)),
  is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),

  signature TEXT,
  signature_hash TEXT,
  content_hash TEXT,

  created_run_id TEXT,
  updated_run_id TEXT,

  FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE,
  FOREIGN KEY (fs_node_id) REFERENCES fs_nodes(fs_node_id) ON DELETE SET NULL,
  FOREIGN KEY (created_run_id) REFERENCES index_runs(run_id) ON DELETE SET NULL,
  FOREIGN KEY (updated_run_id) REFERENCES index_runs(run_id) ON DELETE SET NULL,

  UNIQUE(project_id, stable_key)
);

CREATE INDEX IF NOT EXISTS idx_code_objects_project_type
ON code_objects(project_id, object_type);

CREATE INDEX IF NOT EXISTS idx_code_objects_fs_node
ON code_objects(fs_node_id);

CREATE INDEX IF NOT EXISTS idx_code_objects_name
ON code_objects(project_id, name);

CREATE INDEX IF NOT EXISTS idx_code_objects_qualified_name
ON code_objects(project_id, qualified_name);

CREATE INDEX IF NOT EXISTS idx_code_objects_stable_key
ON code_objects(project_id, stable_key);

CREATE INDEX IF NOT EXISTS idx_code_objects_external
ON code_objects(project_id, is_external);


-- ============================================================
-- 4. External package model
-- ============================================================

CREATE TABLE IF NOT EXISTS external_packages (
  object_id TEXT PRIMARY KEY,

  ecosystem TEXT NOT NULL CHECK (
    ecosystem IN (
      'npm',
      'pip',
      'maven',
      'gradle',
      'cargo',
      'go',
      'dotnet',
      'ruby',
      'php',
      'unknown'
    )
  ),

  package_name TEXT NOT NULL,
  package_path TEXT,
  version_requirement TEXT,
  resolved_version TEXT,

  import_specifier TEXT NOT NULL,

  FOREIGN KEY (object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_external_packages_ecosystem_name
ON external_packages(ecosystem, package_name);

CREATE INDEX IF NOT EXISTS idx_external_packages_import_specifier
ON external_packages(import_specifier);


CREATE TABLE IF NOT EXISTS external_symbols (
  object_id TEXT PRIMARY KEY,
  package_object_id TEXT NOT NULL,

  symbol_name TEXT NOT NULL,
  import_name TEXT,
  local_name TEXT,

  FOREIGN KEY (object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (package_object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_external_symbols_package
ON external_symbols(package_object_id);

CREATE INDEX IF NOT EXISTS idx_external_symbols_symbol
ON external_symbols(symbol_name);

CREATE INDEX IF NOT EXISTS idx_external_symbols_local_name
ON external_symbols(local_name);


-- ============================================================
-- 5. Raw import evidence
-- ============================================================

CREATE TABLE IF NOT EXISTS imports (
  import_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,

  importer_file_object_id TEXT NOT NULL,
  imported_object_id TEXT,

  import_specifier TEXT NOT NULL,
  resolved_path TEXT,

  import_kind TEXT NOT NULL CHECK (
    import_kind IN (
      'default',
      'named',
      'namespace',
      'wildcard',
      'side_effect',
      'commonjs',
      'dynamic',
      'unknown'
    )
  ),

  imported_name TEXT,
  local_name TEXT,

  is_external INTEGER NOT NULL DEFAULT 0 CHECK (is_external IN (0, 1)),
  is_resolved INTEGER NOT NULL DEFAULT 0 CHECK (is_resolved IN (0, 1)),

  source_line INTEGER,
  source_col INTEGER,

  raw_text TEXT,

  created_run_id TEXT,

  FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE,
  FOREIGN KEY (importer_file_object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (imported_object_id) REFERENCES code_objects(object_id) ON DELETE SET NULL,
  FOREIGN KEY (created_run_id) REFERENCES index_runs(run_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_imports_importer
ON imports(importer_file_object_id);

CREATE INDEX IF NOT EXISTS idx_imports_imported
ON imports(imported_object_id);

CREATE INDEX IF NOT EXISTS idx_imports_specifier
ON imports(project_id, import_specifier);

CREATE INDEX IF NOT EXISTS idx_imports_external
ON imports(project_id, is_external);

CREATE INDEX IF NOT EXISTS idx_imports_local_name
ON imports(project_id, local_name);


-- ============================================================
-- 6. Raw export evidence
-- ============================================================

CREATE TABLE IF NOT EXISTS exports (
  export_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,

  exporter_file_object_id TEXT NOT NULL,
  exported_object_id TEXT,

  export_kind TEXT NOT NULL CHECK (
    export_kind IN (
      'named',
      'default',
      'wildcard',
      'reexport',
      'module_exports',
      'unknown'
    )
  ),

  exported_name TEXT,
  local_name TEXT,
  source_specifier TEXT,

  source_line INTEGER,
  source_col INTEGER,

  raw_text TEXT,

  created_run_id TEXT,

  FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE,
  FOREIGN KEY (exporter_file_object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (exported_object_id) REFERENCES code_objects(object_id) ON DELETE SET NULL,
  FOREIGN KEY (created_run_id) REFERENCES index_runs(run_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_exports_file
ON exports(exporter_file_object_id);

CREATE INDEX IF NOT EXISTS idx_exports_object
ON exports(exported_object_id);

CREATE INDEX IF NOT EXISTS idx_exports_name
ON exports(project_id, exported_name);

CREATE INDEX IF NOT EXISTS idx_exports_source_specifier
ON exports(project_id, source_specifier);


-- ============================================================
-- 7. Canonical deterministic relationship graph
-- ============================================================

CREATE TABLE IF NOT EXISTS object_edges (
  edge_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,

  source_object_id TEXT NOT NULL,
  target_object_id TEXT NOT NULL,

  edge_type TEXT NOT NULL CHECK (
    edge_type IN (
      'owns',
      'contains',
      'defines',
      'calls',
      'imports',
      'uses_external',
      'uses_schema',
      'input_schema',
      'output_schema',
      'internal_schema',
      'references_type',
      'inherits',
      'implements',
      'exports',
      'reexports',
      'route_handler',
      'consumes_route'
    )
  ),

  evidence_kind TEXT NOT NULL CHECK (
    evidence_kind IN (
      'ast',
      'import',
      'export_stmt',
      'type_annotation',
      'schema_declaration',
      'call_expr',
      'inheritance',
      'implements',
      'route_registration',
      'route_reference',
      'api_reference',
      'config',
      'package_manifest',
      'user_defined'
    )
  ),

  evidence_file_id TEXT,
  source_line INTEGER,
  source_col INTEGER,

  confidence TEXT NOT NULL DEFAULT 'exact' CHECK (
    confidence IN ('exact', 'inferred_static', 'unresolved')
  ),

  created_run_id TEXT,

  FOREIGN KEY (project_id) REFERENCES projects(project_id) ON DELETE CASCADE,
  FOREIGN KEY (source_object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (target_object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (evidence_file_id) REFERENCES fs_nodes(fs_node_id) ON DELETE SET NULL,
  FOREIGN KEY (created_run_id) REFERENCES index_runs(run_id) ON DELETE SET NULL,

  UNIQUE(project_id, source_object_id, target_object_id, edge_type, evidence_kind, source_line, source_col)
);

CREATE INDEX IF NOT EXISTS idx_edges_source_type
ON object_edges(source_object_id, edge_type);

CREATE INDEX IF NOT EXISTS idx_edges_target_type
ON object_edges(target_object_id, edge_type);

CREATE INDEX IF NOT EXISTS idx_edges_project_type
ON object_edges(project_id, edge_type);

CREATE INDEX IF NOT EXISTS idx_edges_source_target
ON object_edges(source_object_id, target_object_id);

CREATE INDEX IF NOT EXISTS idx_edges_closure_seed
ON object_edges(project_id, source_object_id);

CREATE INDEX IF NOT EXISTS idx_edges_project_target
ON object_edges(project_id, target_object_id);

CREATE INDEX IF NOT EXISTS idx_edges_evidence_file
ON object_edges(evidence_file_id);


-- ============================================================
-- 8. Function input/output fast path
-- Also keep canonical graph edges:
-- function -> schema edge_type = input_schema
-- function -> schema edge_type = output_schema
-- ============================================================

CREATE TABLE IF NOT EXISTS function_io (
  function_object_id TEXT PRIMARY KEY,

  input_schema_object_id TEXT,
  output_schema_object_id TEXT,

  input_raw TEXT,
  output_raw TEXT,

  is_async INTEGER NOT NULL DEFAULT 0 CHECK (is_async IN (0, 1)),
  throws_raw TEXT,

  FOREIGN KEY (function_object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (input_schema_object_id) REFERENCES code_objects(object_id) ON DELETE SET NULL,
  FOREIGN KEY (output_schema_object_id) REFERENCES code_objects(object_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_function_io_input_schema
ON function_io(input_schema_object_id);

CREATE INDEX IF NOT EXISTS idx_function_io_output_schema
ON function_io(output_schema_object_id);


-- ============================================================
-- 9. Schema/data-shape field details
-- ============================================================

CREATE TABLE IF NOT EXISTS schema_fields (
  field_id TEXT PRIMARY KEY,
  schema_object_id TEXT NOT NULL,

  field_name TEXT NOT NULL,
  field_type_raw TEXT NOT NULL,

  referenced_schema_object_id TEXT,

  is_required INTEGER CHECK (is_required IN (0, 1)),
  default_value TEXT,

  source_line INTEGER,
  source_col INTEGER,

  FOREIGN KEY (schema_object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (referenced_schema_object_id) REFERENCES code_objects(object_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_schema_fields_schema
ON schema_fields(schema_object_id);

CREATE INDEX IF NOT EXISTS idx_schema_fields_referenced_schema
ON schema_fields(referenced_schema_object_id);

CREATE INDEX IF NOT EXISTS idx_schema_fields_name
ON schema_fields(schema_object_id, field_name);


-- ============================================================
-- 10. Route/component extension tables
-- Optional but useful for web projects.
-- The route itself is still a code_object with object_type = 'route'.
-- ============================================================

CREATE TABLE IF NOT EXISTS route_details (
  route_object_id TEXT PRIMARY KEY,

  http_method TEXT,
  route_path TEXT NOT NULL,
  handler_object_id TEXT,

  framework TEXT,
  source_file_object_id TEXT,

  FOREIGN KEY (route_object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (handler_object_id) REFERENCES code_objects(object_id) ON DELETE SET NULL,
  FOREIGN KEY (source_file_object_id) REFERENCES code_objects(object_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_route_details_path
ON route_details(route_path);

CREATE INDEX IF NOT EXISTS idx_route_details_method_path
ON route_details(http_method, route_path);

CREATE INDEX IF NOT EXISTS idx_route_details_handler
ON route_details(handler_object_id);


CREATE TABLE IF NOT EXISTS component_details (
  component_object_id TEXT PRIMARY KEY,

  framework TEXT,
  props_schema_object_id TEXT,
  state_schema_object_id TEXT,

  FOREIGN KEY (component_object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (props_schema_object_id) REFERENCES code_objects(object_id) ON DELETE SET NULL,
  FOREIGN KEY (state_schema_object_id) REFERENCES code_objects(object_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_component_details_props_schema
ON component_details(props_schema_object_id);

CREATE INDEX IF NOT EXISTS idx_component_details_state_schema
ON component_details(state_schema_object_id);


-- ============================================================
-- 11. Optional AI-generated descriptions
-- Not deterministic. Never required for graph traversal.
-- ============================================================

CREATE TABLE IF NOT EXISTS object_descriptions (
  description_id TEXT PRIMARY KEY,
  object_id TEXT NOT NULL,

  description TEXT NOT NULL,
  generated_by TEXT,
  generated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

  source_run_id TEXT,
  confidence REAL,

  FOREIGN KEY (object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (source_run_id) REFERENCES index_runs(run_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_object_descriptions_object
ON object_descriptions(object_id);


-- ============================================================
-- 12. Optional user/code documentation
-- Includes docstrings, JSDoc, comments, markdown docs, user notes.
-- Not required for deterministic retrieval.
-- ============================================================

CREATE TABLE IF NOT EXISTS object_docs (
  doc_id TEXT PRIMARY KEY,
  object_id TEXT NOT NULL,

  doc_type TEXT NOT NULL CHECK (
    doc_type IN (
      'docstring',
      'jsdoc',
      'comment',
      'markdown',
      'user_note',
      'generated'
    )
  ),

  content TEXT NOT NULL,

  source TEXT NOT NULL CHECK (
    source IN ('code', 'user', 'generated')
  ),

  source_file_id TEXT,
  start_line INTEGER,
  end_line INTEGER,

  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

  FOREIGN KEY (object_id) REFERENCES code_objects(object_id) ON DELETE CASCADE,
  FOREIGN KEY (source_file_id) REFERENCES fs_nodes(fs_node_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_object_docs_object
ON object_docs(object_id);

CREATE INDEX IF NOT EXISTS idx_object_docs_source_file
ON object_docs(source_file_id);

CREATE INDEX IF NOT EXISTS idx_object_docs_type
ON object_docs(doc_type);


-- ============================================================
-- 13. Optional FTS for docs/descriptions only
-- This must not be used as source of deterministic graph truth.
-- ============================================================

CREATE VIRTUAL TABLE IF NOT EXISTS object_docs_fts
USING fts5(
  doc_id UNINDEXED,
  object_id UNINDEXED,
  content
);

CREATE VIRTUAL TABLE IF NOT EXISTS object_descriptions_fts
USING fts5(
  description_id UNINDEXED,
  object_id UNINDEXED,
  description
);


-- ============================================================
-- 14. Useful views
-- ============================================================

CREATE VIEW IF NOT EXISTS v_code_objects_with_file AS
SELECT
  co.object_id,
  co.project_id,
  co.object_type,
  co.name,
  co.qualified_name,
  co.stable_key,
  co.language,
  co.fs_node_id,
  fs.path AS file_path,
  co.start_line,
  co.end_line,
  co.visibility,
  co.is_exported,
  co.is_external,
  co.signature
FROM code_objects co
LEFT JOIN fs_nodes fs
  ON fs.fs_node_id = co.fs_node_id;


CREATE VIEW IF NOT EXISTS v_function_data_shapes AS
SELECT
  f.object_id AS function_object_id,
  f.name AS function_name,
  f.qualified_name AS function_qualified_name,

  input_schema.object_id AS input_schema_object_id,
  input_schema.name AS input_schema_name,
  input_schema.qualified_name AS input_schema_qualified_name,

  output_schema.object_id AS output_schema_object_id,
  output_schema.name AS output_schema_name,
  output_schema.qualified_name AS output_schema_qualified_name,

  fio.input_raw,
  fio.output_raw,
  fio.is_async,
  fio.throws_raw
FROM function_io fio
JOIN code_objects f
  ON f.object_id = fio.function_object_id
LEFT JOIN code_objects input_schema
  ON input_schema.object_id = fio.input_schema_object_id
LEFT JOIN code_objects output_schema
  ON output_schema.object_id = fio.output_schema_object_id;


CREATE VIEW IF NOT EXISTS v_external_usage AS
SELECT
  e.edge_id,
  e.project_id,
  source.object_id AS source_object_id,
  source.object_type AS source_type,
  source.name AS source_name,
  source.qualified_name AS source_qualified_name,

  target.object_id AS target_object_id,
  target.object_type AS target_type,
  target.name AS target_name,
  target.qualified_name AS target_qualified_name,

  e.edge_type,
  e.evidence_kind,
  e.source_line,
  e.source_col
FROM object_edges e
JOIN code_objects source
  ON source.object_id = e.source_object_id
JOIN code_objects target
  ON target.object_id = e.target_object_id
WHERE target.is_external = 1
   OR e.edge_type IN ('imports', 'uses_external');


-- ============================================================
-- 15. Query templates
-- Keep here as comments for implementation reference.
-- ============================================================

-- Full project tree:
--
-- WITH RECURSIVE tree AS (
--   SELECT
--     fs_node_id,
--     parent_fs_node_id,
--     node_type,
--     name,
--     path,
--     0 AS depth
--   FROM fs_nodes
--   WHERE project_id = :project_id
--     AND parent_fs_node_id IS NULL
--
--   UNION ALL
--
--   SELECT
--     child.fs_node_id,
--     child.parent_fs_node_id,
--     child.node_type,
--     child.name,
--     child.path,
--     tree.depth + 1
--   FROM fs_nodes child
--   JOIN tree ON child.parent_fs_node_id = tree.fs_node_id
-- )
-- SELECT *
-- FROM tree
-- ORDER BY path;


-- Complete dependency closure:
--
-- WITH RECURSIVE dependency_closure AS (
--   SELECT
--     e.source_object_id,
--     e.target_object_id,
--     e.edge_type,
--     1 AS depth,
--     printf('%s>%s', e.source_object_id, e.target_object_id) AS path
--   FROM object_edges e
--   WHERE e.source_object_id = :root_object_id
--     AND e.edge_type IN (
--       'calls',
--       'imports',
--       'uses_schema',
--       'input_schema',
--       'output_schema',
--       'internal_schema',
--       'references_type',
--       'inherits',
--       'implements',
--       'uses_external',
--       'route_handler'
--     )
--
--   UNION ALL
--
--   SELECT
--     e.source_object_id,
--     e.target_object_id,
--     e.edge_type,
--     dc.depth + 1,
--     dc.path || '>' || e.target_object_id
--   FROM object_edges e
--   JOIN dependency_closure dc
--     ON e.source_object_id = dc.target_object_id
--   WHERE e.edge_type IN (
--       'calls',
--       'imports',
--       'uses_schema',
--       'input_schema',
--       'output_schema',
--       'internal_schema',
--       'references_type',
--       'inherits',
--       'implements',
--       'uses_external',
--       'route_handler'
--     )
--     AND instr(dc.path, e.target_object_id) = 0
-- )
-- SELECT DISTINCT
--   dc.depth,
--   dc.edge_type,
--   target.object_type,
--   target.name,
--   target.qualified_name,
--   target.is_external,
--   target.language
-- FROM dependency_closure dc
-- JOIN code_objects target
--   ON target.object_id = dc.target_object_id
-- ORDER BY dc.depth, target.object_type, target.qualified_name;
