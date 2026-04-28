from __future__ import annotations

import hashlib
import logging
import sqlite3
import uuid
from pathlib import Path

from indexing.model.models import NormalizedIndexDelta
from indexing.model.stable_key_service import StableKeyService
from indexing.scanner.models import FsNodeSnapshot

from .models import SnapshotReadModel

logger = logging.getLogger(__name__)


class IndexRepository:
    """SQLite mutation layer for deterministic schema."""

    def __init__(self, db_path: Path | str, schema_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path)
        self.schema_path = Path(schema_path) if schema_path else Path(__file__).with_name("schema.sql")
        self.keys = StableKeyService()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def initialize(self) -> None:
        schema = self.schema_path.read_text(encoding="utf-8")
        with self.connect() as conn:
            conn.executescript(schema)
            conn.commit()

    def _project_id(self, repo_root: str) -> str:
        return hashlib.sha1(str(Path(repo_root).resolve()).encode("utf-8")).hexdigest()[:32]

    def begin_run(self, repo_root: str, run_type: str) -> str:
        repo_root_resolved = str(Path(repo_root).resolve())
        project_id = self._project_id(repo_root_resolved)
        run_id = uuid.uuid4().hex
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO projects(project_id, root_path, name, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(project_id) DO UPDATE SET
                    root_path=excluded.root_path,
                    name=excluded.name,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (project_id, repo_root_resolved, Path(repo_root_resolved).name or "project"),
            )
            conn.execute(
                """
                INSERT INTO index_runs(run_id, project_id, run_type, status)
                VALUES (?, ?, ?, 'running')
                """,
                (run_id, project_id, run_type),
            )
            conn.commit()
        return run_id

    def mark_run_complete(self, run_id: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE index_runs SET status='success', finished_at=CURRENT_TIMESTAMP WHERE run_id=?",
                (run_id,),
            )
            conn.commit()

    def mark_run_failed(self, run_id: str, error: str) -> None:
        logger.error("Index run failed run_id=%s error=%s", run_id, error)
        with self.connect() as conn:
            conn.execute(
                "UPDATE index_runs SET status='failed', finished_at=CURRENT_TIMESTAMP WHERE run_id=?",
                (run_id,),
            )
            conn.commit()

    def read_snapshot(self) -> SnapshotReadModel:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT path, node_type, content_hash, size_bytes, last_modified_ms, language, file_role, is_indexed
                FROM fs_nodes
                WHERE is_deleted=0
                """
            ).fetchall()
        nodes = {
            r["path"]: FsNodeSnapshot(
                path=r["path"],
                node_type=r["node_type"],
                content_hash=r["content_hash"],
                size_bytes=r["size_bytes"],
                last_modified_ms=r["last_modified_ms"],
                language=r["language"],
                file_role=r["file_role"] if "file_role" in r.keys() else None,
                is_indexed=bool(r["is_indexed"]),
            )
            for r in rows
        }
        return SnapshotReadModel(nodes)

    def apply_delta(self, delta: NormalizedIndexDelta, run_id: str | None = None) -> None:
        if run_id is None:
            raise ValueError("run_id is required")
        repo_root = delta.scan_result.repo_root
        project_id = self._project_id(repo_root)
        with self.connect() as conn:
            try:
                conn.execute("BEGIN")
                fs_ids = self._upsert_fs_nodes(conn, project_id, delta, run_id)
                self._upsert_code_objects(conn, project_id, delta, fs_ids, run_id)
                self._upsert_external_packages(conn, delta)
                self._upsert_external_symbols(conn, delta)
                self._upsert_imports(conn, project_id, delta, run_id)
                self._upsert_exports(conn, project_id, delta, run_id)
                self._upsert_edges(conn, project_id, delta, fs_ids, run_id)
                self._upsert_function_io(conn, delta)
                self._upsert_schema_fields(conn, delta)
                self._upsert_routes(conn, delta)
                self._mark_deleted(conn, project_id, delta)
                self._update_run_counts(conn, run_id, delta)
                conn.commit()
            except Exception:
                conn.rollback()
                logger.exception("Delta apply failed")
                raise

    def _upsert_fs_nodes(self, conn: sqlite3.Connection, project_id: str, delta: NormalizedIndexDelta, run_id: str) -> dict[str, str]:
        fs_ids: dict[str, str] = {}
        for node in sorted(delta.scan_result.fs_nodes, key=lambda n: (n.path.count("/"), n.path)):
            fs_id = self.keys.fs_node_id(project_id, node.path)
            parent_id = self.keys.fs_node_id(project_id, node.parent_path) if node.parent_path else None
            fs_ids[node.path] = fs_id
            conn.execute(
                """
                INSERT INTO fs_nodes(
                    fs_node_id, project_id, parent_fs_node_id, node_type, name, path, absolute_path,
                    language, extension, file_role, size_bytes, content_hash, last_modified_ms,
                    is_indexed, is_deleted, created_run_id, updated_run_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(project_id, path) DO UPDATE SET
                    parent_fs_node_id=excluded.parent_fs_node_id,
                    node_type=excluded.node_type,
                    name=excluded.name,
                    absolute_path=excluded.absolute_path,
                    language=excluded.language,
                    extension=excluded.extension,
                    file_role=excluded.file_role,
                    size_bytes=excluded.size_bytes,
                    content_hash=excluded.content_hash,
                    last_modified_ms=excluded.last_modified_ms,
                    is_indexed=excluded.is_indexed,
                    is_deleted=0,
                    updated_run_id=excluded.updated_run_id
                """,
                (
                    fs_id,
                    project_id,
                    parent_id,
                    str(node.node_type),
                    node.name,
                    node.path,
                    node.absolute_path,
                    node.language,
                    node.extension,
                    node.file_role,
                    node.size_bytes,
                    node.content_hash,
                    node.last_modified_ms,
                    1 if node.is_indexed else 0,
                    run_id,
                    run_id,
                ),
            )
        return fs_ids

    def _upsert_code_objects(self, conn: sqlite3.Connection, project_id: str, delta: NormalizedIndexDelta, fs_ids: dict[str, str], run_id: str) -> None:
        for obj in delta.code_objects:
            fs_node_id = fs_ids.get(obj.file_path or "")
            span = obj.span
            conn.execute(
                """
                INSERT INTO code_objects(
                    object_id, project_id, object_type, name, qualified_name, stable_key, language, fs_node_id,
                    start_line, end_line, start_col, end_col, visibility, is_exported, is_external,
                    is_deleted, signature, signature_hash, content_hash, created_run_id, updated_run_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, stable_key) DO UPDATE SET
                    object_type=excluded.object_type,
                    name=excluded.name,
                    qualified_name=excluded.qualified_name,
                    language=excluded.language,
                    fs_node_id=excluded.fs_node_id,
                    start_line=excluded.start_line,
                    end_line=excluded.end_line,
                    start_col=excluded.start_col,
                    end_col=excluded.end_col,
                    visibility=excluded.visibility,
                    is_exported=excluded.is_exported,
                    is_external=excluded.is_external,
                    is_deleted=0,
                    signature=excluded.signature,
                    signature_hash=excluded.signature_hash,
                    content_hash=excluded.content_hash,
                    updated_run_id=excluded.updated_run_id
                """,
                (
                    obj.object_id,
                    project_id,
                    str(obj.object_type),
                    obj.name,
                    obj.qualified_name,
                    obj.stable_key,
                    obj.language,
                    fs_node_id,
                    span.start_line if span else None,
                    span.end_line if span else None,
                    span.start_col if span else None,
                    span.end_col if span else None,
                    obj.visibility,
                    1 if obj.is_exported else 0,
                    1 if obj.is_external else 0,
                    obj.signature,
                    obj.signature_hash,
                    obj.content_hash,
                    run_id,
                    run_id,
                ),
            )

    def _upsert_external_packages(self, conn: sqlite3.Connection, delta: NormalizedIndexDelta) -> None:
        for p in delta.external_packages:
            conn.execute(
                """
                INSERT INTO external_packages(object_id, ecosystem, package_name, package_path, version_requirement, resolved_version, import_specifier)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(object_id) DO UPDATE SET
                    ecosystem=excluded.ecosystem,
                    package_name=excluded.package_name,
                    package_path=excluded.package_path,
                    version_requirement=excluded.version_requirement,
                    resolved_version=excluded.resolved_version,
                    import_specifier=excluded.import_specifier
                """,
                (p.object_id, p.ecosystem, p.package_name, p.package_path, p.version_requirement, p.resolved_version, p.import_specifier),
            )

    def _upsert_external_symbols(self, conn: sqlite3.Connection, delta: NormalizedIndexDelta) -> None:
        for s in delta.external_symbols:
            conn.execute(
                """
                INSERT INTO external_symbols(object_id, package_object_id, symbol_name, import_name, local_name)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(object_id) DO UPDATE SET
                    package_object_id=excluded.package_object_id,
                    symbol_name=excluded.symbol_name,
                    import_name=excluded.import_name,
                    local_name=excluded.local_name
                """,
                (s.object_id, s.package_object_id, s.symbol_name, s.import_name, s.local_name),
            )

    def _upsert_imports(self, conn: sqlite3.Connection, project_id: str, delta: NormalizedIndexDelta, run_id: str) -> None:
        for i in delta.imports:
            conn.execute(
                """
                INSERT OR REPLACE INTO imports(
                    import_id, project_id, importer_file_object_id, imported_object_id, import_specifier, resolved_path,
                    import_kind, imported_name, local_name, is_external, is_resolved, source_line, source_col, raw_text, created_run_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    i.import_id,
                    project_id,
                    i.importer_file_object_id,
                    i.imported_object_id,
                    i.import_specifier,
                    i.resolved_path,
                    i.import_kind,
                    i.imported_name,
                    i.local_name,
                    1 if i.is_external else 0,
                    1 if i.is_resolved else 0,
                    i.source_line,
                    i.source_col,
                    i.raw_text,
                    run_id,
                ),
            )

    def _upsert_exports(self, conn: sqlite3.Connection, project_id: str, delta: NormalizedIndexDelta, run_id: str) -> None:
        for e in delta.exports:
            conn.execute(
                """
                INSERT OR REPLACE INTO exports(
                    export_id, project_id, exporter_file_object_id, exported_object_id, export_kind,
                    exported_name, local_name, source_specifier, source_line, source_col, raw_text, created_run_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (e.export_id, project_id, e.exporter_file_object_id, e.exported_object_id, e.export_kind, e.exported_name, e.local_name, e.source_specifier, e.source_line, e.source_col, e.raw_text, run_id),
            )

    def _upsert_edges(self, conn: sqlite3.Connection, project_id: str, delta: NormalizedIndexDelta, fs_ids: dict[str, str], run_id: str) -> None:
        for e in delta.edges:
            evidence_file_id = fs_ids.get(e.evidence_file_path or "")
            conn.execute(
                """
                INSERT OR IGNORE INTO object_edges(
                    edge_id, project_id, source_object_id, target_object_id, edge_type, evidence_kind,
                    evidence_file_id, source_line, source_col, confidence, created_run_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (e.edge_id, project_id, e.source_object_id, e.target_object_id, str(e.edge_type), e.evidence_kind, evidence_file_id, e.source_line, e.source_col, e.confidence, run_id),
            )

    def _upsert_function_io(self, conn: sqlite3.Connection, delta: NormalizedIndexDelta) -> None:
        for f in delta.function_io:
            conn.execute(
                """
                INSERT INTO function_io(function_object_id, input_schema_object_id, output_schema_object_id, input_raw, output_raw, is_async, throws_raw)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(function_object_id) DO UPDATE SET
                    input_schema_object_id=excluded.input_schema_object_id,
                    output_schema_object_id=excluded.output_schema_object_id,
                    input_raw=excluded.input_raw,
                    output_raw=excluded.output_raw,
                    is_async=excluded.is_async,
                    throws_raw=excluded.throws_raw
                """,
                (f.function_object_id, f.input_schema_object_id, f.output_schema_object_id, f.input_raw, f.output_raw, 1 if f.is_async else 0, f.throws_raw),
            )

    def _upsert_schema_fields(self, conn: sqlite3.Connection, delta: NormalizedIndexDelta) -> None:
        for f in delta.schema_fields:
            conn.execute(
                """
                INSERT OR REPLACE INTO schema_fields(
                    field_id, schema_object_id, field_name, field_type_raw, referenced_schema_object_id,
                    is_required, default_value, source_line, source_col
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (f.field_id, f.schema_object_id, f.field_name, f.field_type_raw, f.referenced_schema_object_id, None if f.is_required is None else 1 if f.is_required else 0, f.default_value, f.source_line, f.source_col),
            )

    def _upsert_routes(self, conn: sqlite3.Connection, delta: NormalizedIndexDelta) -> None:
        for r in delta.routes:
            conn.execute(
                """
                INSERT INTO route_details(route_object_id, http_method, route_path, handler_object_id, framework, source_file_object_id)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(route_object_id) DO UPDATE SET
                    http_method=excluded.http_method,
                    route_path=excluded.route_path,
                    handler_object_id=excluded.handler_object_id,
                    framework=excluded.framework,
                    source_file_object_id=excluded.source_file_object_id
                """,
                (r.route_object_id, r.http_method, r.route_path, r.handler_object_id, r.framework, r.source_file_object_id),
            )

    def _mark_deleted(self, conn: sqlite3.Connection, project_id: str, delta: NormalizedIndexDelta) -> None:
        for d in delta.scan_result.deleted_nodes:
            conn.execute(
                "UPDATE fs_nodes SET is_deleted=1, updated_run_id=NULL WHERE project_id=? AND path=?",
                (project_id, d.path),
            )
            fs_id = self.keys.fs_node_id(project_id, d.path)
            conn.execute(
                "UPDATE code_objects SET is_deleted=1 WHERE project_id=? AND fs_node_id=?",
                (project_id, fs_id),
            )

    def _update_run_counts(self, conn: sqlite3.Connection, run_id: str, delta: NormalizedIndexDelta) -> None:
        conn.execute(
            """
            UPDATE index_runs
            SET scanned_files=?, extracted_files=?, deleted_files=?, warnings_count=?
            WHERE run_id=?
            """,
            (
                len(delta.scan_result.indexable_files),
                len(delta.scan_result.changed_or_new_files),
                len(delta.scan_result.deleted_files),
                len(delta.warnings) + len(delta.scan_result.warnings),
                run_id,
            ),
        )
