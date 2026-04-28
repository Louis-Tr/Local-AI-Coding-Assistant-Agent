from __future__ import annotations

import json
import logging
import re
from indexing.scanner.models import FileRecord
from .base import FileExtractor
from .models import (
    CallFact, ContractFact, ContractFieldFact, ContractKind, ExtractedFileFacts,
    ExtractionStats, ImportFact, ImportKind, ParameterFact, RouteFact, RouteUsageFact, SymbolFact, SymbolKind,
)
from .utils import line_span, safe_env_content, stable_shape_hash

logger = logging.getLogger(__name__)


class RegexExtractor(FileExtractor):
    """Best-effort deterministic file-local extractor for non-Python languages.

    This intentionally avoids semantic resolution. It only emits facts visible in the file text.
    """

    TS_FUNC_RE = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)\s*(?::\s*([^\{=>]+))?", re.M)
    TS_CONST_FUNC_RE = re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>", re.M)
    TS_CLASS_RE = re.compile(r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)", re.M)
    TS_METHOD_RE = re.compile(r"^\s*(?:public|private|protected|static|async|readonly|\s)*\s*([A-Za-z_$][\w$]*)\s*\(([^)]*)\)\s*(?::\s*([^\{=>]+))?\s*\{", re.M)
    TS_IMPORT_FROM_RE = re.compile(r"^\s*import\s+(.+?)\s+from\s+['\"]([^'\"]+)['\"]", re.M)
    TS_IMPORT_SIDE_RE = re.compile(r"^\s*import\s+['\"]([^'\"]+)['\"]", re.M)
    TS_INTERFACE_RE = re.compile(r"^\s*(?:export\s+)?interface\s+([A-Za-z_$][\w$]*)[^{]*\{", re.M)
    TS_TYPE_RE = re.compile(r"^\s*(?:export\s+)?type\s+([A-Za-z_$][\w$]*)\s*=\s*\{", re.M)
    TS_ROUTE_RE = re.compile(r"\b(?:app|router|server|fastify)\.(get|post|put|patch|delete|options|head)\s*\(\s*['\"]([^'\"]+)['\"]", re.I)
    FETCH_ROUTE_USAGE_RE = re.compile(r"\bfetch\s*\(\s*(?:`([^`]+)`|'([^']+)'|\"([^\"]+)\")", re.M)
    AXIOS_METHOD_ROUTE_USAGE_RE = re.compile(r"\baxios\.(get|post|put|patch|delete|head|options)\s*\(\s*(?:`([^`]+)`|'([^']+)'|\"([^\"]+)\")", re.I | re.M)
    CALL_RE = re.compile(r"\b([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\s*\(")

    JAVA_CLASS_RE = re.compile(r"^\s*(?:public|private|protected|abstract|final|static|\s)*\s*(class|interface|enum|record)\s+([A-Za-z_$][\w$]*)", re.M)
    JAVA_METHOD_RE = re.compile(r"^\s*(?:public|private|protected|static|final|abstract|synchronized|\s)+[\w<>\[\], ?]+\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)\s*(?:throws\s+[\w, ]+)?\s*\{", re.M)
    JAVA_IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([\w.*]+)\s*;", re.M)

    PY_LIKE_IMPORT_RE = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\s+(.+)|import\s+([\w., ]+))", re.M)

    def extract(self, file_record: FileRecord, content: str) -> ExtractedFileFacts:
        logger.info("Regex extraction started file=%s language=%s", file_record.path, file_record.language)
        if file_record.language == "env":
            content = safe_env_content(content)
            logger.debug("Sanitized env values before extraction file=%s", file_record.path)
        lines = content.splitlines()
        symbols: list[SymbolFact] = []
        imports: list[ImportFact] = []
        calls: list[CallFact] = []
        routes: list[RouteFact] = []
        route_usages: list[RouteUsageFact] = []
        contracts: list[ContractFact] = []
        warnings: list[str] = []

        lang = file_record.language or ""
        if lang in {"javascript", "typescript", "jsx", "tsx", "mdx"} or file_record.extension in {".js", ".jsx", ".ts", ".tsx"}:
            self._extract_ts_like(content, lines, symbols, imports, calls, routes, route_usages, contracts)
        elif lang in {"java", "kotlin", "csharp"}:
            self._extract_java_like(content, lines, symbols, imports, calls, contracts)
        elif lang in {"json", "jsonc"}:
            self._extract_json(file_record, content, lines, symbols, contracts, warnings)
        elif lang in {"yaml", "toml", "ini", "env", "xml", "properties"}:
            self._extract_config(file_record, content, lines, symbols, contracts)
        else:
            self._extract_generic(content, lines, symbols, imports, calls)

        logger.info("Regex extraction completed file=%s symbols=%s imports=%s calls=%s routes=%s route_usages=%s contracts=%s warnings=%s", file_record.path, len(symbols), len(imports), len(calls), len(routes), len(route_usages), len(contracts), len(warnings))
        return self._result(file_record, symbols, imports, calls, routes, route_usages, contracts, warnings)

    def _span_for_match(self, content: str, lines: list[str], match: re.Match[str]):
        start = content.count("\n", 0, match.start())
        return line_span(lines, start)

    def _parse_params(self, raw: str) -> tuple[ParameterFact, ...]:
        facts = []
        for part in [p.strip() for p in raw.split(",") if p.strip()]:
            name = part.split(":", 1)[0].strip().lstrip("...").split("=")[0].strip()
            type_text = part.split(":", 1)[1].split("=")[0].strip() if ":" in part else None
            facts.append(ParameterFact(name=name, type_text=type_text, is_required="=" not in part and "?" not in name))
        return tuple(facts)

    def _extract_ts_like(self, content, lines, symbols, imports, calls, routes, route_usages, contracts) -> None:
        for m in self.TS_IMPORT_FROM_RE.finditer(content):
            imported, module = m.group(1).strip(), m.group(2)
            span = self._span_for_match(content, lines, m)
            kind = ImportKind.NAMED if "{" in imported else ImportKind.DEFAULT
            imports.append(ImportFact(module, imported, None, kind, span, m.group(0).strip()))
            logger.debug("TS import found module=%s imported=%s", module, imported)
        for m in self.TS_IMPORT_SIDE_RE.finditer(content):
            imports.append(ImportFact(m.group(1), None, None, ImportKind.SIDE_EFFECT, self._span_for_match(content, lines, m), m.group(0).strip()))

        for regex, kind in [(self.TS_CLASS_RE, SymbolKind.CLASS), (self.TS_FUNC_RE, SymbolKind.FUNCTION), (self.TS_CONST_FUNC_RE, SymbolKind.FUNCTION)]:
            for m in regex.finditer(content):
                name = m.group(1)
                symbols.append(SymbolFact(name=name, kind=kind, qualified_name=name, span=self._span_for_match(content, lines, m), signature_text=m.group(0).strip(), return_type_text=(m.group(3).strip() if regex is self.TS_FUNC_RE and m.lastindex and m.lastindex >= 3 and m.group(3) else None), is_async="async" in m.group(0)))
                logger.debug("TS symbol found name=%s kind=%s", name, kind)

        for m in self.TS_INTERFACE_RE.finditer(content):
            self._extract_object_contract(content, lines, m, m.group(1), "typescript_interface", contracts, SymbolKind.CONTRACT)
        for m in self.TS_TYPE_RE.finditer(content):
            self._extract_object_contract(content, lines, m, m.group(1), "typescript_type", contracts, SymbolKind.CONTRACT)

        for m in self.TS_ROUTE_RE.finditer(content):
            routes.append(RouteFact(method=m.group(1).upper(), path=m.group(2), handler_qualified_name=None, span=self._span_for_match(content, lines, m), framework="js_router", raw_text=m.group(0)))
            logger.debug("TS route found method=%s path=%s", m.group(1).upper(), m.group(2))

        for m in self.FETCH_ROUTE_USAGE_RE.finditer(content):
            raw_path = m.group(1) or m.group(2) or m.group(3)
            normalized_path = self._normalize_route_usage_path(raw_path)
            if normalized_path:
                route_usages.append(
                    RouteUsageFact(
                        path=normalized_path,
                        method=None,
                        caller_qualified_name=None,
                        span=self._span_for_match(content, lines, m),
                        framework="fetch",
                        raw_text=m.group(0),
                    )
                )
                logger.debug("TS route usage found framework=fetch path=%s", normalized_path)

        for m in self.AXIOS_METHOD_ROUTE_USAGE_RE.finditer(content):
            raw_path = m.group(2) or m.group(3) or m.group(4)
            normalized_path = self._normalize_route_usage_path(raw_path)
            if normalized_path:
                route_usages.append(
                    RouteUsageFact(
                        path=normalized_path,
                        method=m.group(1).upper(),
                        caller_qualified_name=None,
                        span=self._span_for_match(content, lines, m),
                        framework="axios",
                        raw_text=m.group(0),
                    )
                )
                logger.debug("TS route usage found framework=axios method=%s path=%s", m.group(1).upper(), normalized_path)

        for m in self.CALL_RE.finditer(content):
            callee = m.group(1)
            if callee in {"if", "for", "while", "switch", "catch", "function"}:
                continue
            calls.append(CallFact(None, callee, self._span_for_match(content, lines, m), m.group(0)))

    def _normalize_route_usage_path(self, raw_path: str | None) -> str | None:
        if not raw_path:
            return None
        path = raw_path.strip()
        if not path:
            return None

        # Strip a literal origin if present. Keep only exact visible path evidence.
        for prefix in ("http://", "https://"):
            if path.startswith(prefix):
                slash = path.find("/", len(prefix))
                if slash == -1:
                    return None
                path = path[slash:]
                break

        # Remove query/hash/template suffix. `/sum?a=${a}` becomes `/sum`.
        path = path.split("?", 1)[0].split("#", 1)[0].strip()
        if not path.startswith("/"):
            return None
        return path or None

    def _extract_object_contract(self, content, lines, match, name, fmt, contracts, symbol_kind) -> None:
        start_line = content.count("\n", 0, match.start())
        brace = content.find("{", match.end() - 1)
        depth = 0
        end_pos = brace
        for idx in range(brace, len(content)):
            if content[idx] == "{": depth += 1
            elif content[idx] == "}":
                depth -= 1
                if depth == 0:
                    end_pos = idx
                    break
        body = content[brace + 1:end_pos]
        fields = []
        for fm in re.finditer(r"^\s*([A-Za-z_$][\w$]*)(\?)?\s*:\s*([^;\n,]+)", body, re.M):
            fields.append(ContractFieldFact(fm.group(1), fm.group(1), fm.group(3).strip(), not bool(fm.group(2))))
        end_line = content.count("\n", 0, end_pos)
        field_tuple = tuple(fields)
        contracts.append(ContractFact(name, ContractKind.DTO, fmt, line_span(lines, start_line, end_line), field_tuple, stable_shape_hash(field_tuple)))
        logger.debug("Object contract found name=%s format=%s fields=%s", name, fmt, len(fields))

    def _extract_java_like(self, content, lines, symbols, imports, calls, contracts) -> None:
        for m in self.JAVA_IMPORT_RE.finditer(content):
            imports.append(ImportFact(m.group(1), None, None, ImportKind.MODULE, self._span_for_match(content, lines, m), m.group(0).strip()))
        for m in self.JAVA_CLASS_RE.finditer(content):
            name = m.group(2)
            symbols.append(SymbolFact(name, SymbolKind.CLASS if m.group(1) != "interface" else SymbolKind.CONTRACT, name, self._span_for_match(content, lines, m), m.group(0).strip()))
        for m in self.JAVA_METHOD_RE.finditer(content):
            name = m.group(1)
            symbols.append(SymbolFact(name, SymbolKind.METHOD, name, self._span_for_match(content, lines, m), m.group(0).strip(), parameters=self._parse_params(m.group(2))))
        for m in self.CALL_RE.finditer(content):
            calls.append(CallFact(None, m.group(1), self._span_for_match(content, lines, m), m.group(0)))

    def _extract_json(self, file_record, content, lines, symbols, contracts, warnings) -> None:
        try:
            parsed = json.loads(content)
        except Exception as exc:
            warnings.append(f"JSON parse failed {file_record.path}: {exc}")
            logger.warning(warnings[-1])
            self._extract_config(file_record, content, lines, symbols, contracts)
            return
        fields = []
        if isinstance(parsed, dict):
            for key, value in parsed.items():
                fields.append(ContractFieldFact(str(key), str(key), type(value).__name__, True))
        field_tuple = tuple(fields)
        name = file_record.path.rsplit("/", 1)[-1]
        symbols.append(SymbolFact(name, SymbolKind.CONFIG, name, line_span(lines, 0, max(0, len(lines)-1))))
        contracts.append(ContractFact(name, ContractKind.CONFIG, "json", line_span(lines, 0, max(0, len(lines)-1)), field_tuple, stable_shape_hash(field_tuple)))

    def _extract_config(self, file_record, content, lines, symbols, contracts) -> None:
        fields = []
        for line in content.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            key = None
            if "=" in stripped:
                key = stripped.split("=", 1)[0].strip()
            elif ":" in stripped:
                key = stripped.split(":", 1)[0].strip()
            if key:
                fields.append(ContractFieldFact(key, key, None, False, None))
        name = file_record.path.rsplit("/", 1)[-1]
        symbols.append(SymbolFact(name, SymbolKind.CONFIG, name, line_span(lines, 0, max(0, len(lines)-1))))
        field_tuple = tuple(fields)
        contracts.append(ContractFact(name, ContractKind.CONFIG, file_record.language or "config", line_span(lines, 0, max(0, len(lines)-1)), field_tuple, stable_shape_hash(field_tuple)))

    def _extract_generic(self, content, lines, symbols, imports, calls) -> None:
        for m in self.PY_LIKE_IMPORT_RE.finditer(content):
            module = m.group(1) or m.group(3) or ""
            imported = m.group(2)
            imports.append(ImportFact(module.strip(), imported.strip() if imported else None, None, ImportKind.UNKNOWN, self._span_for_match(content, lines, m), m.group(0).strip()))
        for m in self.CALL_RE.finditer(content):
            calls.append(CallFact(None, m.group(1), self._span_for_match(content, lines, m), m.group(0)))

    def _result(self, file_record, symbols, imports, calls, routes, route_usages, contracts, warnings):
        field_count = sum(len(c.fields) for c in contracts)
        return ExtractedFileFacts(
            file_path=file_record.path, language=file_record.language, content_hash=file_record.content_hash,
            symbols=tuple(symbols), imports=tuple(imports), calls=tuple(calls), routes=tuple(routes), route_usages=tuple(route_usages), contracts=tuple(contracts),
            stats=ExtractionStats(len(symbols), len(imports), len(calls), len(routes), len(contracts), field_count, len(warnings)),
            warnings=tuple(warnings),
        )
