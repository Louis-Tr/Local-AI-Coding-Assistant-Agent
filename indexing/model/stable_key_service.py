from __future__ import annotations

import hashlib
import re


class StableKeyService:
    def object_id(self, stable_key: str) -> str:
        return self._hash(stable_key, 32)

    def fs_node_id(self, project_id: str, path: str) -> str:
        return self._hash(f"fs:{project_id}:{self._clean(path)}", 32)

    def project_key(self, root_path: str) -> str:
        return f"project:{self._hash(root_path, 16)}"

    def fs_object_key(self, path: str) -> str:
        return f"fs:{self._clean(path)}"

    def file_key(self, path: str) -> str:
        return f"file:{self._clean(path)}"

    def symbol_key(self, file_path: str, kind: str, qualified_name: str, start_line: int | None = None) -> str:
        base = f"{self._clean(file_path)}:{kind}:{qualified_name}:{start_line or ''}"
        return f"object:{kind}:{self._hash(base, 16)}:{self._clean(qualified_name)[:80]}"

    def route_key(self, file_path: str, method: str | None, path: str) -> str:
        return f"route:{self._hash(file_path + ':' + str(method) + ':' + path, 16)}:{self._clean(method or 'ANY')}:{self._clean(path)[:80]}"

    def schema_key(self, file_path: str, name: str, fmt: str) -> str:
        return f"schema:{self._hash(file_path + ':' + name + ':' + fmt, 16)}:{self._clean(name)[:80]}"

    def external_package_key(self, ecosystem: str, import_specifier: str) -> str:
        return f"external_package:{ecosystem}:{self._clean(import_specifier)}"

    def external_symbol_key(self, ecosystem: str, import_specifier: str, symbol: str, local_name: str | None = None) -> str:
        return f"external_symbol:{ecosystem}:{self._clean(import_specifier)}:{self._clean(symbol)}:{self._clean(local_name or symbol)}"

    def edge_id(self, source_id: str, target_id: str, edge_type: str, evidence: str | None = None) -> str:
        return self._hash(f"edge:{source_id}:{target_id}:{edge_type}:{evidence or ''}", 32)

    def row_id(self, prefix: str, *parts: object) -> str:
        return self._hash(prefix + ':' + ':'.join(str(p) for p in parts), 32)

    def _clean(self, value: str) -> str:
        value = value.replace("\\", "/").strip().lower()
        value = re.sub(r"[^a-z0-9_./:-]+", "_", value)
        return value.strip("._/") or "root"

    def _hash(self, value: str, length: int = 16) -> str:
        return hashlib.sha1(value.encode("utf-8")).hexdigest()[:length]
