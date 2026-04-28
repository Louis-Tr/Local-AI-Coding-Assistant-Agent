from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Iterable

from .models import DependencyHitView, EdgeView, EntityView, TreeNodeView

logger = logging.getLogger(__name__)

OWNERSHIP_EDGE_TYPES: tuple[str, ...] = ("contains", "defines", "owns")
DEPENDENCY_EDGE_TYPES: tuple[str, ...] = (
    "calls", "imports", "uses_external", "uses_schema", "input_schema", "output_schema",
    "internal_schema", "references_type", "inherits", "implements", "route_handler", "consumes_route",
)
USAGE_EDGE_TYPES: tuple[str, ...] = DEPENDENCY_EDGE_TYPES


class IndexReadView:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def get_latest_project_id(self) -> str | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT project_id FROM index_runs ORDER BY started_at DESC LIMIT 1"
            ).fetchone()
            if row:
                return str(row["project_id"])
            row = conn.execute(
                "SELECT project_id FROM projects ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
        return str(row["project_id"]) if row else None

    def get_entity(self, entity_id: str) -> EntityView | None:
        with self.connect() as conn:
            row = conn.execute(self._object_sql() + " WHERE co.object_id=?", (entity_id,)).fetchone()
        return self._entity(row) if row else None

    def get_entity_by_key(self, stable_key: str) -> EntityView | None:
        with self.connect() as conn:
            row = conn.execute(self._object_sql() + " WHERE co.stable_key=?", (stable_key,)).fetchone()
        return self._entity(row) if row else None

    def get_file_object_by_path(self, path: str) -> EntityView | None:
        normalized = path.replace("\\", "/").strip("/")
        with self.connect() as conn:
            row = conn.execute(
                self._object_sql() + " WHERE co.object_type='file' AND fs.path=? AND co.is_deleted=0",
                (normalized,),
            ).fetchone()
        return self._entity(row) if row else None

    def search_entities(self, query: str, limit: int = 20, object_types: tuple[str, ...] = ()) -> list[EntityView]:
        pattern = f"%{query}%"
        type_filter = ""
        args: list[object] = [pattern, pattern, pattern, pattern]
        if object_types:
            type_filter = " AND co.object_type IN (%s)" % ",".join("?" for _ in object_types)
            args.extend(object_types)
        args.extend([query, query, query.replace("\\", "/"), limit])
        with self.connect() as conn:
            rows = conn.execute(
                self._object_sql()
                + f"""
                WHERE co.is_deleted=0
                  AND (
                    co.name LIKE ?
                    OR co.qualified_name LIKE ?
                    OR co.stable_key LIKE ?
                    OR fs.path LIKE ?
                  )
                  {type_filter}
                ORDER BY
                  CASE
                    WHEN co.name = ? THEN 0
                    WHEN co.qualified_name = ? THEN 1
                    WHEN fs.path = ? THEN 2
                    ELSE 3
                  END,
                  co.object_type,
                  co.name
                LIMIT ?
                """,
                args,
            ).fetchall()
        return [self._entity(r) for r in rows]

    def fts_search(self, query: str, limit: int = 20) -> list[EntityView]:
        return self.search_entities(query, limit)

    def find_best_object(self, query: str, object_types: tuple[str, ...] = ()) -> EntityView | None:
        hits = self.search_entities(query, limit=1, object_types=object_types)
        return hits[0] if hits else None

    def get_edges_from(self, entity_id: str, edge_types: list[str] | None = None) -> list[EdgeView]:
        sql = "SELECT * FROM object_edges WHERE source_object_id=?"
        args: list[object] = [entity_id]
        if edge_types:
            sql += " AND edge_type IN (%s)" % ",".join("?" for _ in edge_types)
            args.extend(edge_types)
        with self.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [self._edge(r) for r in rows]

    def get_edges_to(self, entity_id: str, edge_types: list[str] | None = None) -> list[EdgeView]:
        sql = "SELECT * FROM object_edges WHERE target_object_id=?"
        args: list[object] = [entity_id]
        if edge_types:
            sql += " AND edge_type IN (%s)" % ",".join("?" for _ in edge_types)
            args.extend(edge_types)
        with self.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [self._edge(r) for r in rows]

    def get_project_tree(self, project_id: str | None = None) -> list[TreeNodeView]:
        project_id = project_id or self.get_latest_project_id()
        if not project_id:
            return []
        with self.connect() as conn:
            rows = conn.execute(
                """
                WITH RECURSIVE tree AS (
                  SELECT * FROM fs_nodes
                  WHERE project_id=? AND parent_fs_node_id IS NULL AND is_deleted=0
                  UNION ALL
                  SELECT child.*
                  FROM fs_nodes child
                  JOIN tree parent ON child.parent_fs_node_id=parent.fs_node_id
                  WHERE child.is_deleted=0
                )
                SELECT * FROM tree ORDER BY path
                """,
                (project_id,),
            ).fetchall()
        return [self._tree(r) for r in rows]

    def get_tree_subtree(self, fs_node_id: str) -> list[TreeNodeView]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                WITH RECURSIVE subtree AS (
                  SELECT * FROM fs_nodes WHERE fs_node_id=? AND is_deleted=0
                  UNION ALL
                  SELECT child.*
                  FROM fs_nodes child
                  JOIN subtree parent ON child.parent_fs_node_id=parent.fs_node_id
                  WHERE child.is_deleted=0
                )
                SELECT * FROM subtree ORDER BY path
                """,
                (fs_node_id,),
            ).fetchall()
        return [self._tree(r) for r in rows]

    def get_owned_objects(
        self,
        root_object_id: str,
        edge_types: tuple[str, ...] = OWNERSHIP_EDGE_TYPES,
        max_depth: int = 20,
    ) -> list[EntityView]:
        placeholders = ",".join("?" for _ in edge_types)
        args: list[object] = [root_object_id, *edge_types, max_depth, *edge_types]
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                WITH RECURSIVE owned AS (
                  SELECT e.target_object_id AS object_id, 1 AS depth,
                         e.source_object_id || '>' || e.target_object_id AS path
                  FROM object_edges e
                  WHERE e.source_object_id=? AND e.edge_type IN ({placeholders})
                  UNION ALL
                  SELECT e.target_object_id AS object_id, owned.depth + 1,
                         owned.path || '>' || e.target_object_id
                  FROM object_edges e
                  JOIN owned ON e.source_object_id=owned.object_id
                  WHERE owned.depth < ?
                    AND e.edge_type IN ({placeholders})
                    AND instr(owned.path, e.target_object_id)=0
                )
                {self._object_sql()}
                JOIN owned ON owned.object_id=co.object_id
                WHERE co.is_deleted=0
                ORDER BY owned.depth, co.object_type, co.qualified_name, co.name
                """,
                args,
            ).fetchall()
        return [self._entity(r) for r in rows]

    def get_owner_chain(
        self,
        object_id: str,
        edge_types: tuple[str, ...] = OWNERSHIP_EDGE_TYPES,
        max_depth: int = 20,
    ) -> list[EntityView]:
        placeholders = ",".join("?" for _ in edge_types)
        args: list[object] = [object_id, *edge_types, max_depth, *edge_types]
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                WITH RECURSIVE owners AS (
                  SELECT e.source_object_id AS object_id, 1 AS depth,
                         e.target_object_id || '<' || e.source_object_id AS path
                  FROM object_edges e
                  WHERE e.target_object_id=? AND e.edge_type IN ({placeholders})
                  UNION ALL
                  SELECT e.source_object_id AS object_id, owners.depth + 1,
                         owners.path || '<' || e.source_object_id
                  FROM object_edges e
                  JOIN owners ON e.target_object_id=owners.object_id
                  WHERE owners.depth < ?
                    AND e.edge_type IN ({placeholders})
                    AND instr(owners.path, e.source_object_id)=0
                )
                {self._object_sql()}
                JOIN owners ON owners.object_id=co.object_id
                WHERE co.is_deleted=0
                ORDER BY owners.depth, co.object_type, co.qualified_name, co.name
                """,
                args,
            ).fetchall()
        return [self._entity(r) for r in rows]

    def get_edges_between(self, object_ids: Iterable[str], edge_types: tuple[str, ...] = ()) -> list[EdgeView]:
        ids = tuple(dict.fromkeys(object_ids))
        if not ids:
            return []
        id_placeholders = ",".join("?" for _ in ids)
        type_filter = ""
        args: list[object] = [*ids, *ids]
        if edge_types:
            type_filter = " AND edge_type IN (%s)" % ",".join("?" for _ in edge_types)
            args.extend(edge_types)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM object_edges
                WHERE source_object_id IN ({id_placeholders})
                  AND target_object_id IN ({id_placeholders})
                  {type_filter}
                ORDER BY edge_type, source_line
                """,
                args,
            ).fetchall()
        return [self._edge(r) for r in rows]

    def get_boundary_edges(
        self,
        object_ids: Iterable[str],
        direction: str,
        edge_types: tuple[str, ...] = USAGE_EDGE_TYPES,
    ) -> list[DependencyHitView]:
        ids = tuple(dict.fromkeys(object_ids))
        if not ids:
            return []
        id_placeholders = ",".join("?" for _ in ids)
        type_placeholders = ",".join("?" for _ in edge_types)
        if direction == "outbound":
            sql = f"""
            SELECT * FROM object_edges
            WHERE source_object_id IN ({id_placeholders})
              AND target_object_id NOT IN ({id_placeholders})
              AND edge_type IN ({type_placeholders})
            ORDER BY edge_type, source_line
            """
            args: list[object] = [*ids, *ids, *edge_types]
        elif direction == "inbound":
            sql = f"""
            SELECT * FROM object_edges
            WHERE target_object_id IN ({id_placeholders})
              AND source_object_id NOT IN ({id_placeholders})
              AND edge_type IN ({type_placeholders})
            ORDER BY edge_type, source_line
            """
            args = [*ids, *ids, *edge_types]
        else:
            raise ValueError("direction must be 'outbound' or 'inbound'")
        with self.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return self._dependency_hits_from_rows(rows, direction=direction, depth=1)

    def get_dependency_hits(
        self,
        root_object_id: str,
        edge_types: tuple[str, ...] = DEPENDENCY_EDGE_TYPES,
        max_depth: int = 20,
        direction: str = "outbound",
    ) -> list[DependencyHitView]:
        placeholders = ",".join("?" for _ in edge_types)
        if direction == "outbound":
            root_where = "e.source_object_id=?"
            next_join = "e.source_object_id = c.current_object_id"
            next_id = "e.target_object_id"
        elif direction == "inbound":
            root_where = "e.target_object_id=?"
            next_join = "e.target_object_id = c.current_object_id"
            next_id = "e.source_object_id"
        else:
            raise ValueError("direction must be 'outbound' or 'inbound'")
        sql = f"""
        WITH RECURSIVE closure AS (
          SELECT e.edge_id, e.source_object_id, e.target_object_id, e.edge_type,
                 1 AS depth, {next_id} AS current_object_id,
                 ? || '>' || {next_id} AS path
          FROM object_edges e
          WHERE {root_where}
            AND e.edge_type IN ({placeholders})
          UNION ALL
          SELECT e.edge_id, e.source_object_id, e.target_object_id, e.edge_type,
                 c.depth + 1, {next_id} AS current_object_id,
                 c.path || '>' || {next_id}
          FROM object_edges e
          JOIN closure c ON {next_join}
          WHERE c.depth < ?
            AND e.edge_type IN ({placeholders})
            AND instr(c.path, {next_id})=0
        )
        SELECT oe.*, closure.depth
        FROM closure
        JOIN object_edges oe ON oe.edge_id=closure.edge_id
        ORDER BY closure.depth, oe.edge_type, oe.source_line
        """
        args: list[object] = [root_object_id, root_object_id, *edge_types, max_depth, *edge_types]
        with self.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return self._dependency_hits_from_rows(rows, direction=direction)

    def get_dependency_closure(self, root_object_id: str, edge_types: tuple[str, ...] = (), max_depth: int = 20) -> list[EdgeView]:
        return [hit.edge for hit in self.get_dependency_hits(root_object_id, edge_types or DEPENDENCY_EDGE_TYPES, max_depth, "outbound")]

    def get_function_data_shapes(self, function_object_id: str) -> dict[str, object | None]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM v_function_data_shapes WHERE function_object_id=?",
                (function_object_id,),
            ).fetchone()
        if not row:
            return {"input_raw": None, "output_raw": None, "input_schema": None, "output_schema": None, "internal_schemas": []}
        input_schema = self.get_entity(row["input_schema_object_id"]) if row["input_schema_object_id"] else None
        output_schema = self.get_entity(row["output_schema_object_id"]) if row["output_schema_object_id"] else None
        schema_edges = self.get_edges_from(function_object_id, ["input_schema", "output_schema", "uses_schema", "internal_schema", "references_type"])
        schema_ids = tuple(dict.fromkeys(e.to_entity_id for e in schema_edges))
        internal_schemas = [obj for obj in (self.get_entity(i) for i in schema_ids) if obj is not None]
        return {
            "input_raw": row["input_raw"],
            "output_raw": row["output_raw"],
            "input_schema": input_schema,
            "output_schema": output_schema,
            "internal_schemas": internal_schemas,
        }

    def _dependency_hits_from_rows(self, rows: list[sqlite3.Row], *, direction: str, depth: int | None = None) -> list[DependencyHitView]:
        cache: dict[str, EntityView] = {}
        best_by_key: dict[tuple[str, str], DependencyHitView] = {}

        for r in rows:
            edge = self._edge(r)
            d = int(depth if depth is not None else r["depth"])
            key = (edge.id, direction)

            source = cache.get(edge.from_entity_id) or self.get_entity(edge.from_entity_id)
            target = cache.get(edge.to_entity_id) or self.get_entity(edge.to_entity_id)
            if source is None or target is None:
                continue

            cache[source.id] = source
            cache[target.id] = target

            if direction == "outbound":
                reason = f"{source.display_name} --{edge.edge_type}--> {target.display_name} depth={d}"
            else:
                reason = f"{source.display_name} --{edge.edge_type}--> {target.display_name} inbound_depth={d}"

            hit = DependencyHitView(d, edge, source, target, direction, reason)
            current = best_by_key.get(key)
            if current is None or hit.depth < current.depth:
                best_by_key[key] = hit

        return sorted(best_by_key.values(), key=lambda h: (h.depth, h.edge.edge_type, h.source.display_name, h.target.display_name))

    def _object_sql(self) -> str:
        return """
        SELECT
            co.object_id AS id,
            co.stable_key,
            co.object_type AS entity_type,
            co.name AS display_name,
            od.description AS description,
            NULL AS purpose_summary,
            fs.path AS file_path,
            co.start_line,
            co.end_line
        FROM code_objects co
        LEFT JOIN fs_nodes fs ON fs.fs_node_id = co.fs_node_id
        LEFT JOIN object_descriptions od ON od.object_id = co.object_id
        """

    def _entity(self, r) -> EntityView:
        return EntityView(
            r["id"], r["stable_key"], r["entity_type"], r["display_name"],
            r["description"], r["purpose_summary"], r["file_path"], r["start_line"], r["end_line"],
        )

    def _edge(self, r) -> EdgeView:
        return EdgeView(
            r["edge_id"], r["source_object_id"], r["target_object_id"], r["edge_type"],
            None, f'{r["evidence_kind"]}:{r["source_line"]}:{r["source_col"]}', r["confidence"],
        )

    def _tree(self, r) -> TreeNodeView:
        return TreeNodeView(r["fs_node_id"], r["parent_fs_node_id"], r["node_type"], r["name"], r["path"], None)
