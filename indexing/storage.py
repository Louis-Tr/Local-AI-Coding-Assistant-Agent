from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .models import DependencyEdge, IndexNode

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS index_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_type TEXT NOT NULL,
    status TEXT NOT NULL,
    repo_path TEXT NOT NULL,
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TEXT,
    scanned_files INTEGER NOT NULL DEFAULT 0,
    indexed_files INTEGER NOT NULL DEFAULT 0,
    changed_files INTEGER NOT NULL DEFAULT 0,
    deleted_files INTEGER NOT NULL DEFAULT 0,
    warnings_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    language TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    layer TEXT NOT NULL DEFAULT 'unknown',
    target_type TEXT NOT NULL DEFAULT 'file',
    indexed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    deleted INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS index_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stable_id TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    path TEXT,
    language TEXT,

    layer TEXT NOT NULL DEFAULT 'unknown',
    target_type TEXT NOT NULL DEFAULT 'unknown',
    operation TEXT NOT NULL DEFAULT 'none',

    parent_stable_id TEXT,
    start_line INTEGER,
    end_line INTEGER,
    source_hash TEXT,

    route_method TEXT,
    route_path TEXT,
    schema_name TEXT,
    table_name TEXT,
    package_name TEXT,
    module_name TEXT,

    metadata_json TEXT NOT NULL DEFAULT '{}',
    text TEXT
);

CREATE TABLE IF NOT EXISTS containment_edges (
    parent_id INTEGER NOT NULL,
    child_id INTEGER NOT NULL,
    PRIMARY KEY(parent_id, child_id),
    FOREIGN KEY(parent_id) REFERENCES index_nodes(id) ON DELETE CASCADE,
    FOREIGN KEY(child_id) REFERENCES index_nodes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS dependency_edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    edge_type TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(source_id, target_id, edge_type, metadata_json),
    FOREIGN KEY(source_id) REFERENCES index_nodes(id) ON DELETE CASCADE,
    FOREIGN KEY(target_id) REFERENCES index_nodes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS symbol_index (
    node_id INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    normalized_symbol TEXT NOT NULL,
    kind TEXT NOT NULL,
    layer TEXT,
    target_type TEXT,
    path TEXT,
    FOREIGN KEY(node_id) REFERENCES index_nodes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS metadata_index (
    node_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    FOREIGN KEY(node_id) REFERENCES index_nodes(id) ON DELETE CASCADE
);

CREATE VIRTUAL TABLE IF NOT EXISTS context_fts USING fts5(
    stable_id UNINDEXED,
    content,
    tokenize='porter unicode61'
);

CREATE INDEX IF NOT EXISTS idx_files_layer ON files(layer);
CREATE INDEX IF NOT EXISTS idx_files_target_type ON files(target_type);

CREATE INDEX IF NOT EXISTS idx_nodes_kind ON index_nodes(kind);
CREATE INDEX IF NOT EXISTS idx_nodes_path ON index_nodes(path);
CREATE INDEX IF NOT EXISTS idx_nodes_name ON index_nodes(name);
CREATE INDEX IF NOT EXISTS idx_nodes_layer ON index_nodes(layer);
CREATE INDEX IF NOT EXISTS idx_nodes_target_type ON index_nodes(target_type);
CREATE INDEX IF NOT EXISTS idx_nodes_route ON index_nodes(route_method, route_path);
CREATE INDEX IF NOT EXISTS idx_nodes_schema ON index_nodes(schema_name);
CREATE INDEX IF NOT EXISTS idx_nodes_table ON index_nodes(table_name);
CREATE INDEX IF NOT EXISTS idx_nodes_package ON index_nodes(package_name);

CREATE INDEX IF NOT EXISTS idx_symbol_norm ON symbol_index(normalized_symbol);
CREATE INDEX IF NOT EXISTS idx_symbol_kind ON symbol_index(kind);
CREATE INDEX IF NOT EXISTS idx_symbol_layer_target ON symbol_index(layer, target_type);

CREATE INDEX IF NOT EXISTS idx_dep_source ON dependency_edges(source_id);
CREATE INDEX IF NOT EXISTS idx_dep_target ON dependency_edges(target_id);
"""


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def _loads(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return fallback


class SQLiteIndexStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self.conn.executescript(SCHEMA_SQL)
        self._migrate_existing_schema()
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def _migrate_existing_schema(self) -> None:
        self._ensure_column("files", "layer", "TEXT NOT NULL DEFAULT 'unknown'")
        self._ensure_column("files", "target_type", "TEXT NOT NULL DEFAULT 'file'")

        self._ensure_column("index_nodes", "layer", "TEXT NOT NULL DEFAULT 'unknown'")
        self._ensure_column("index_nodes", "target_type", "TEXT NOT NULL DEFAULT 'unknown'")
        self._ensure_column("index_nodes", "operation", "TEXT NOT NULL DEFAULT 'none'")
        self._ensure_column("index_nodes", "route_method", "TEXT")
        self._ensure_column("index_nodes", "route_path", "TEXT")
        self._ensure_column("index_nodes", "schema_name", "TEXT")
        self._ensure_column("index_nodes", "table_name", "TEXT")
        self._ensure_column("index_nodes", "package_name", "TEXT")
        self._ensure_column("index_nodes", "module_name", "TEXT")

        self._ensure_column("symbol_index", "layer", "TEXT")
        self._ensure_column("symbol_index", "target_type", "TEXT")

    def _ensure_column(self, table: str, column: str, definition: str) -> None:
        rows = self.conn.execute(f"PRAGMA table_info({table})").fetchall()
        existing = {str(row["name"]) for row in rows}
        if column not in existing:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def begin_run(self, run_type: str, repo_path: Path) -> int:
        cur = self.conn.execute(
            "INSERT INTO index_runs(run_type, status, repo_path) VALUES (?, 'running', ?)",
            (run_type, str(repo_path)),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def complete_run(
        self,
        run_id: int,
        *,
        status: str,
        scanned_files: int,
        indexed_files: int,
        changed_files: int,
        deleted_files: int,
        warnings: list[str],
    ) -> None:
        self.conn.execute(
            """
            UPDATE index_runs
            SET status=?, completed_at=CURRENT_TIMESTAMP, scanned_files=?, indexed_files=?,
                changed_files=?, deleted_files=?, warnings_json=?
            WHERE id=?
            """,
            (status, scanned_files, indexed_files, changed_files, deleted_files, _json(warnings), run_id),
        )
        self.conn.commit()

    def latest_run(self) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM index_runs ORDER BY id DESC LIMIT 1").fetchone()

    def has_successful_run(self) -> bool:
        row = self.conn.execute("SELECT 1 FROM index_runs WHERE status='success' LIMIT 1").fetchone()
        return row is not None

    def file_hashes(self) -> dict[str, str]:
        rows = self.conn.execute("SELECT path, source_hash FROM files WHERE deleted=0").fetchall()
        return {str(row["path"]): str(row["source_hash"]) for row in rows}

    def replace_index(
        self,
        *,
        files: Iterable[dict[str, Any]],
        nodes: list[IndexNode],
        containment: list[tuple[str, str]],
        dependencies: list[DependencyEdge],
    ) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM context_fts")
            self.conn.execute("DELETE FROM metadata_index")
            self.conn.execute("DELETE FROM symbol_index")
            self.conn.execute("DELETE FROM dependency_edges")
            self.conn.execute("DELETE FROM containment_edges")
            self.conn.execute("DELETE FROM index_nodes")
            self.conn.execute("DELETE FROM files")

            for file in files:
                self.conn.execute(
                    """
                    INSERT INTO files(path, language, source_hash, size_bytes, mtime_ns, layer, target_type, deleted)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        file["path"],
                        file["language"],
                        file["source_hash"],
                        file["size_bytes"],
                        file["mtime_ns"],
                        file.get("layer", "unknown"),
                        file.get("target_type", "file"),
                    ),
                )

            node_id_by_stable: dict[str, int] = {}
            for node in nodes:
                cur = self.conn.execute(
                    """
                    INSERT INTO index_nodes(
                        stable_id, kind, name, qualified_name, path, language,
                        layer, target_type, operation,
                        parent_stable_id, start_line, end_line, source_hash,
                        route_method, route_path, schema_name, table_name, package_name, module_name,
                        metadata_json, text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        node.stable_id,
                        node.kind,
                        node.name,
                        node.qualified_name,
                        node.path,
                        node.language,
                        node.layer,
                        node.target_type,
                        node.operation,
                        node.parent_stable_id,
                        node.start_line,
                        node.end_line,
                        node.source_hash,
                        node.route_method,
                        node.route_path,
                        node.schema_name,
                        node.table_name,
                        node.package_name,
                        node.module_name,
                        _json(node.metadata),
                        node.text,
                    ),
                )
                node_id = int(cur.lastrowid)
                node_id_by_stable[node.stable_id] = node_id

                self._insert_symbol(node_id, node.name, node)
                if node.qualified_name != node.name:
                    self._insert_symbol(node_id, node.qualified_name, node)
                if node.route_path:
                    self._insert_symbol(node_id, node.route_path, node)
                if node.schema_name:
                    self._insert_symbol(node_id, node.schema_name, node)
                if node.table_name:
                    self._insert_symbol(node_id, node.table_name, node)
                if node.package_name:
                    self._insert_symbol(node_id, node.package_name, node)

                for key, value in node.metadata.items():
                    self._insert_metadata(node_id, key, value)

                content = "\n".join(
                    part
                    for part in [
                        node.kind,
                        node.name,
                        node.qualified_name,
                        node.path or "",
                        node.layer,
                        node.target_type,
                        node.route_method or "",
                        node.route_path or "",
                        node.schema_name or "",
                        node.table_name or "",
                        node.package_name or "",
                        node.text or "",
                        _json(node.metadata),
                    ]
                    if part
                )
                self.conn.execute(
                    "INSERT INTO context_fts(stable_id, content) VALUES (?, ?)",
                    (node.stable_id, content),
                )

            for parent_stable, child_stable in containment:
                parent_id = node_id_by_stable.get(parent_stable)
                child_id = node_id_by_stable.get(child_stable)
                if parent_id is not None and child_id is not None and parent_id != child_id:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO containment_edges(parent_id, child_id) VALUES (?, ?)",
                        (parent_id, child_id),
                    )

            for edge in dependencies:
                source_id = node_id_by_stable.get(edge.source_stable_id)
                target_id = node_id_by_stable.get(edge.target_stable_id)
                if source_id is not None and target_id is not None and source_id != target_id:
                    self.conn.execute(
                        """
                        INSERT OR IGNORE INTO dependency_edges(source_id, target_id, edge_type, confidence, metadata_json)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (source_id, target_id, edge.edge_type, edge.confidence, _json(edge.metadata)),
                    )

    def _insert_symbol(self, node_id: int, symbol: str, node: IndexNode) -> None:
        if not symbol:
            return
        self.conn.execute(
            """
            INSERT INTO symbol_index(node_id, symbol, normalized_symbol, kind, layer, target_type, path)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (node_id, symbol, symbol.lower(), node.kind, node.layer, node.target_type, node.path),
        )

    def _insert_metadata(self, node_id: int, key: str, value: Any) -> None:
        if isinstance(value, (str, int, float, bool)):
            self.conn.execute(
                "INSERT INTO metadata_index(node_id, key, value) VALUES (?, ?, ?)",
                (node_id, key, str(value)),
            )
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, (str, int, float, bool)):
                    self.conn.execute(
                        "INSERT INTO metadata_index(node_id, key, value) VALUES (?, ?, ?)",
                        (node_id, key, str(item)),
                    )

    def node_from_row(self, row: sqlite3.Row) -> IndexNode:
        return IndexNode(
            id=int(row["id"]),
            stable_id=str(row["stable_id"]),
            kind=str(row["kind"]),
            name=str(row["name"]),
            qualified_name=str(row["qualified_name"]),
            path=row["path"],
            language=row["language"],
            layer=str(row["layer"]),
            target_type=str(row["target_type"]),
            operation=str(row["operation"]),
            parent_stable_id=row["parent_stable_id"],
            start_line=row["start_line"],
            end_line=row["end_line"],
            source_hash=row["source_hash"],
            route_method=row["route_method"],
            route_path=row["route_path"],
            schema_name=row["schema_name"],
            table_name=row["table_name"],
            package_name=row["package_name"],
            module_name=row["module_name"],
            metadata=_loads(row["metadata_json"], {}),
            text=row["text"],
        )

    def get_node_by_stable_id(self, stable_id: str) -> IndexNode | None:
        row = self.conn.execute("SELECT * FROM index_nodes WHERE stable_id=?", (stable_id,)).fetchone()
        return self.node_from_row(row) if row else None

    def get_node_by_path(self, path: str, kind: str | None = None) -> IndexNode | None:
        if kind:
            row = self.conn.execute(
                "SELECT * FROM index_nodes WHERE path=? AND kind=? ORDER BY id LIMIT 1",
                (path, kind),
            ).fetchone()
        else:
            row = self.conn.execute(
                """
                SELECT * FROM index_nodes
                WHERE path=?
                ORDER BY CASE kind WHEN 'file' THEN 0 ELSE 1 END, id
                LIMIT 1
                """,
                (path,),
            ).fetchone()
        return self.node_from_row(row) if row else None

    def find_nodes_by_name(self, name: str, kind: str | None = None, limit: int = 20) -> list[IndexNode]:
        norm = name.lower()
        params: list[Any] = [norm]
        kind_sql = ""
        if kind:
            kind_sql = "AND n.kind=?"
            params.append(kind)
        params.append(limit)
        rows = self.conn.execute(
            f"""
            SELECT DISTINCT n.* FROM index_nodes n
            JOIN symbol_index s ON s.node_id=n.id
            WHERE s.normalized_symbol=? {kind_sql}
            ORDER BY n.id
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [self.node_from_row(row) for row in rows]

    def search_symbols(self, query: str, kinds: list[str] | None = None, limit: int = 20) -> list[IndexNode]:
        pattern = f"%{query.lower()}%"
        params: list[Any] = [pattern]
        kind_sql = ""
        if kinds:
            placeholders = ",".join("?" for _ in kinds)
            kind_sql = f" AND n.kind IN ({placeholders})"
            params.extend(kinds)
        params.extend([query.lower(), limit])
        rows = self.conn.execute(
            f"""
            SELECT DISTINCT n.* FROM index_nodes n
            JOIN symbol_index s ON s.node_id=n.id
            WHERE s.normalized_symbol LIKE ? {kind_sql}
            ORDER BY CASE WHEN s.normalized_symbol=? THEN 0 ELSE 1 END, length(s.symbol), n.id
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [self.node_from_row(row) for row in rows]

    def find_nodes(
        self,
        *,
        layer: str | None = None,
        target_type: str | None = None,
        operation: str | None = None,
        kind: str | None = None,
        path: str | None = None,
        name: str | None = None,
        route_method: str | None = None,
        route_path: str | None = None,
        schema_name: str | None = None,
        table_name: str | None = None,
        package_name: str | None = None,
        limit: int = 50,
    ) -> list[IndexNode]:
        clauses: list[str] = []
        params: list[Any] = []

        def add(column: str, value: str | None, *, like: bool = False) -> None:
            if value is None:
                return
            if like:
                clauses.append(f"{column} LIKE ?")
                params.append(f"%{value}%")
            else:
                clauses.append(f"{column} = ?")
                params.append(value)

        add("layer", layer)
        add("target_type", target_type)
        add("operation", operation)
        add("kind", kind)
        add("path", path)
        add("name", name, like=True)
        add("route_method", route_method.upper() if route_method else None)
        add("route_path", route_path, like=True)
        add("schema_name", schema_name, like=True)
        add("table_name", table_name, like=True)
        add("package_name", package_name, like=True)

        where = " AND ".join(clauses) if clauses else "1=1"
        params.append(limit)

        rows = self.conn.execute(
            f"""
            SELECT * FROM index_nodes
            WHERE {where}
            ORDER BY path, start_line, id
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [self.node_from_row(row) for row in rows]

    def search_metadata(self, key: str | None = None, value: str | None = None, limit: int = 50) -> list[IndexNode]:
        clauses: list[str] = []
        params: list[Any] = []
        if key is not None:
            clauses.append("m.key = ?")
            params.append(key)
        if value is not None:
            clauses.append("m.value LIKE ?")
            params.append(f"%{value}%")
        where = " AND ".join(clauses) if clauses else "1=1"
        params.append(limit)
        rows = self.conn.execute(
            f"""
            SELECT DISTINCT n.* FROM index_nodes n
            JOIN metadata_index m ON m.node_id=n.id
            WHERE {where}
            ORDER BY n.id LIMIT ?
            """,
            params,
        ).fetchall()
        return [self.node_from_row(row) for row in rows]

    def search_full_text(self, query: str, limit: int = 20) -> list[IndexNode]:
        safe = " ".join(part.replace('"', "") for part in query.split() if part.strip())
        if not safe:
            return []
        try:
            rows = self.conn.execute(
                """
                SELECT n.* FROM context_fts f
                JOIN index_nodes n ON n.stable_id=f.stable_id
                WHERE context_fts MATCH ?
                ORDER BY bm25(context_fts)
                LIMIT ?
                """,
                (safe, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = self.conn.execute(
                """
                SELECT * FROM index_nodes
                WHERE text LIKE ? OR name LIKE ? OR qualified_name LIKE ? OR path LIKE ?
                LIMIT ?
                """,
                (f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%", limit),
            ).fetchall()
        return [self.node_from_row(row) for row in rows]

    def children(self, stable_id: str) -> list[IndexNode]:
        rows = self.conn.execute(
            """
            SELECT child.* FROM index_nodes parent
            JOIN containment_edges e ON e.parent_id=parent.id
            JOIN index_nodes child ON child.id=e.child_id
            WHERE parent.stable_id=?
            ORDER BY child.path, child.start_line, child.id
            """,
            (stable_id,),
        ).fetchall()
        return [self.node_from_row(row) for row in rows]

    def descendants(self, stable_id: str, max_depth: int = 99) -> list[IndexNode]:
        rows = self.conn.execute(
            """
            WITH RECURSIVE walk(id, depth) AS (
                SELECT child.id, 1 FROM index_nodes parent
                JOIN containment_edges e ON e.parent_id=parent.id
                JOIN index_nodes child ON child.id=e.child_id
                WHERE parent.stable_id=?
                UNION ALL
                SELECT child.id, walk.depth + 1 FROM walk
                JOIN containment_edges e ON e.parent_id=walk.id
                JOIN index_nodes child ON child.id=e.child_id
                WHERE walk.depth < ?
            )
            SELECT DISTINCT n.* FROM walk JOIN index_nodes n ON n.id=walk.id
            ORDER BY n.path, n.start_line, n.id
            """,
            (stable_id, max_depth),
        ).fetchall()
        return [self.node_from_row(row) for row in rows]

    def dependency_edges(
        self,
        stable_id: str,
        direction: str = "out",
        depth: int = 1,
        edge_types: list[str] | None = None,
    ) -> list[DependencyEdge]:
        start = self.get_node_by_stable_id(stable_id)
        if not start or start.id is None:
            return []

        current = {start.id}
        seen: set[tuple[int, int, str, str]] = set()
        out: list[DependencyEdge] = []
        type_set = set(edge_types or [])

        for _ in range(max(depth, 1)):
            next_ids: set[int] = set()
            for node_id in current:
                if direction == "in":
                    rows = self.conn.execute(
                        """
                        SELECT s.stable_id AS source_stable_id, t.stable_id AS target_stable_id,
                               e.edge_type, e.confidence, e.metadata_json, e.source_id, e.target_id
                        FROM dependency_edges e
                        JOIN index_nodes s ON s.id=e.source_id
                        JOIN index_nodes t ON t.id=e.target_id
                        WHERE e.target_id=?
                        """,
                        (node_id,),
                    ).fetchall()
                else:
                    rows = self.conn.execute(
                        """
                        SELECT s.stable_id AS source_stable_id, t.stable_id AS target_stable_id,
                               e.edge_type, e.confidence, e.metadata_json, e.source_id, e.target_id
                        FROM dependency_edges e
                        JOIN index_nodes s ON s.id=e.source_id
                        JOIN index_nodes t ON t.id=e.target_id
                        WHERE e.source_id=?
                        """,
                        (node_id,),
                    ).fetchall()

                for row in rows:
                    if type_set and row["edge_type"] not in type_set:
                        continue
                    key = (int(row["source_id"]), int(row["target_id"]), str(row["edge_type"]), str(row["metadata_json"]))
                    if key not in seen:
                        seen.add(key)
                        out.append(
                            DependencyEdge(
                                source_stable_id=str(row["source_stable_id"]),
                                target_stable_id=str(row["target_stable_id"]),
                                edge_type=str(row["edge_type"]),
                                confidence=float(row["confidence"]),
                                metadata=_loads(row["metadata_json"], {}),
                            )
                        )
                    next_ids.add(int(row["source_id"] if direction == "in" else row["target_id"]))
            current = next_ids
            if not current:
                break

        return out

    def nodes_by_stable_ids(self, stable_ids: Iterable[str]) -> list[IndexNode]:
        ids = list(dict.fromkeys(stable_ids))
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        rows = self.conn.execute(f"SELECT * FROM index_nodes WHERE stable_id IN ({placeholders})", ids).fetchall()
        node_by_id = {str(row["stable_id"]): self.node_from_row(row) for row in rows}
        return [node_by_id[x] for x in ids if x in node_by_id]

    def counts_by_kind(self) -> dict[str, int]:
        rows = self.conn.execute("SELECT kind, count(*) AS c FROM index_nodes GROUP BY kind ORDER BY kind").fetchall()
        return {str(row["kind"]): int(row["c"]) for row in rows}

    def counts_by_layer(self) -> dict[str, int]:
        rows = self.conn.execute("SELECT layer, count(*) AS c FROM index_nodes GROUP BY layer ORDER BY layer").fetchall()
        return {str(row["layer"]): int(row["c"]) for row in rows}

    def counts_by_target_type(self) -> dict[str, int]:
        rows = self.conn.execute("SELECT target_type, count(*) AS c FROM index_nodes GROUP BY target_type ORDER BY target_type").fetchall()
        return {str(row["target_type"]): int(row["c"]) for row in rows}

    def counts_by_edge_type(self) -> dict[str, int]:
        rows = self.conn.execute("SELECT edge_type, count(*) AS c FROM dependency_edges GROUP BY edge_type ORDER BY edge_type").fetchall()
        return {str(row["edge_type"]): int(row["c"]) for row in rows}

    def all_nodes(self) -> list[IndexNode]:
        return [self.node_from_row(row) for row in self.conn.execute("SELECT * FROM index_nodes ORDER BY id").fetchall()]
