from __future__ import annotations

import ast
import logging
from indexing.scanner.models import FileRecord
from .base import FileExtractor
from .models import (
    CallFact, CodeSpan, ContractFact, ContractFieldFact, ContractKind,
    ExtractedFileFacts, ExtractionStats, ImportFact, ImportKind, ParameterFact,
    RouteFact, SymbolFact, SymbolKind,
)
from .utils import find_block_end_by_indent, line_span, stable_shape_hash

logger = logging.getLogger(__name__)


class PythonExtractor(FileExtractor):
    def extract(self, file_record: FileRecord, content: str) -> ExtractedFileFacts:
        logger.info("Python extraction started file=%s", file_record.path)
        warnings: list[str] = []
        symbols: list[SymbolFact] = []
        imports: list[ImportFact] = []
        calls: list[CallFact] = []
        routes: list[RouteFact] = []
        contracts: list[ContractFact] = []
        lines = content.splitlines()
        try:
            tree = ast.parse(content)
        except SyntaxError as exc:
            warning = f"Python parse failed {file_record.path}:{exc.lineno}: {exc.msg}"
            logger.warning(warning)
            warnings.append(warning)
            return self._result(file_record, symbols, imports, calls, routes, contracts, warnings)

        class_stack: list[str] = []
        function_stack: list[str] = []

        def span(node: ast.AST) -> CodeSpan:
            return CodeSpan(
                start_line=getattr(node, "lineno", 1),
                start_col=getattr(node, "col_offset", 0),
                end_line=getattr(node, "end_lineno", getattr(node, "lineno", 1)),
                end_col=getattr(node, "end_col_offset", None),
            )

        def expr_name(node: ast.AST) -> str:
            if isinstance(node, ast.Name):
                return node.id
            if isinstance(node, ast.Attribute):
                base = expr_name(node.value)
                return f"{base}.{node.attr}" if base else node.attr
            if isinstance(node, ast.Call):
                return expr_name(node.func)
            if isinstance(node, ast.Constant):
                return repr(node.value)
            return ast.unparse(node) if hasattr(ast, "unparse") else node.__class__.__name__

        def decorators(node: ast.AST) -> tuple[str, ...]:
            return tuple(expr_name(d) for d in getattr(node, "decorator_list", []))

        def params(args: ast.arguments) -> tuple[ParameterFact, ...]:
            all_args = list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)
            defaults = [None] * (len(all_args) - len(args.defaults)) + list(args.defaults)
            facts: list[ParameterFact] = []
            for arg, default in zip(all_args, defaults):
                type_text = ast.unparse(arg.annotation) if getattr(arg, "annotation", None) is not None else None
                default_text = ast.unparse(default) if default is not None else None
                facts.append(ParameterFact(arg.arg, type_text, default_text, default is None))
            if args.vararg:
                facts.append(ParameterFact("*" + args.vararg.arg, None, None, False))
            if args.kwarg:
                facts.append(ParameterFact("**" + args.kwarg.arg, None, None, False))
            return tuple(facts)

        def add_contract_from_class(node: ast.ClassDef, qn: str) -> None:
            bases = {expr_name(base) for base in node.bases}
            is_contract = bool(bases & {"BaseModel", "pydantic.BaseModel", "TypedDict", "dataclass"}) or any("dataclass" in d for d in decorators(node))
            if not is_contract:
                return
            fields: list[ContractFieldFact] = []
            for child in node.body:
                if isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
                    fields.append(ContractFieldFact(
                        field_path=child.target.id,
                        field_name=child.target.id,
                        field_type=ast.unparse(child.annotation) if child.annotation is not None else None,
                        is_required=child.value is None,
                        default_value_text=ast.unparse(child.value) if child.value is not None else None,
                    ))
            field_tuple = tuple(fields)
            contracts.append(ContractFact(
                name=node.name,
                kind=ContractKind.DTO,
                format="python_class",
                span=span(node),
                fields=field_tuple,
                canonical_shape_hash=stable_shape_hash(field_tuple),
                metadata={"bases": sorted(bases)},
            ))
            logger.debug("Python contract found file=%s name=%s fields=%s", file_record.path, qn, len(fields))

        def add_route_from_decorator(node: ast.AST, handler_qn: str) -> None:
            for d in getattr(node, "decorator_list", []):
                text = expr_name(d)
                lowered = text.lower()
                method = None
                for candidate in ("get", "post", "put", "patch", "delete", "options", "head"):
                    if lowered.endswith("." + candidate) or lowered == candidate:
                        method = candidate.upper()
                        break
                if method is None and not any(x in lowered for x in ("route", "api_route")):
                    continue
                route_path = None
                if isinstance(d, ast.Call) and d.args and isinstance(d.args[0], ast.Constant) and isinstance(d.args[0].value, str):
                    route_path = d.args[0].value
                if route_path:
                    routes.append(RouteFact(method=method, path=route_path, handler_qualified_name=handler_qn, span=span(d), framework="python_decorator", raw_text=text))
                    logger.debug("Python route found file=%s method=%s path=%s handler=%s", file_record.path, method, route_path, handler_qn)

        class Visitor(ast.NodeVisitor):
            def visit_Import(self, node: ast.Import) -> None:
                for alias in node.names:
                    imports.append(ImportFact(alias.name, None, alias.asname, ImportKind.MODULE, span(node), ast.get_source_segment(content, node) or ""))
                self.generic_visit(node)

            def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
                module = "." * node.level + (node.module or "")
                for alias in node.names:
                    imports.append(ImportFact(module, alias.name, alias.asname, ImportKind.NAMED, span(node), ast.get_source_segment(content, node) or ""))
                self.generic_visit(node)

            def visit_ClassDef(self, node: ast.ClassDef) -> None:
                qn = ".".join([*class_stack, node.name]) if class_stack else node.name
                symbols.append(SymbolFact(node.name, SymbolKind.CLASS, qn, span(node), decorators=decorators(node), metadata={"bases": [expr_name(b) for b in node.bases]}))
                add_contract_from_class(node, qn)
                class_stack.append(node.name)
                self.generic_visit(node)
                class_stack.pop()

            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                self._function(node, False)

            def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
                self._function(node, True)

            def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef, is_async: bool) -> None:
                parent = ".".join(class_stack) if class_stack else None
                qn_parts = [*class_stack, node.name]
                qn = ".".join(qn_parts)
                kind = SymbolKind.METHOD if class_stack else SymbolKind.FUNCTION
                return_type = ast.unparse(node.returns) if node.returns is not None else None
                sig = f"{node.name}({', '.join(p.name for p in params(node.args))})" + (f" -> {return_type}" if return_type else "")
                symbols.append(SymbolFact(node.name, kind, qn, span(node), sig, return_type, "private" if node.name.startswith("_") else "public", is_async, parent, decorators(node), params(node.args)))
                add_route_from_decorator(node, qn)
                function_stack.append(qn)
                self.generic_visit(node)
                function_stack.pop()

            def visit_Call(self, node: ast.Call) -> None:
                calls.append(CallFact(function_stack[-1] if function_stack else None, expr_name(node.func), span(node), ast.get_source_segment(content, node)))
                self.generic_visit(node)

        Visitor().visit(tree)
        logger.info("Python extraction completed file=%s symbols=%s imports=%s calls=%s routes=%s contracts=%s warnings=%s", file_record.path, len(symbols), len(imports), len(calls), len(routes), len(contracts), len(warnings))
        return self._result(file_record, symbols, imports, calls, routes, contracts, warnings)

    def _result(self, file_record: FileRecord, symbols, imports, calls, routes, contracts, warnings) -> ExtractedFileFacts:
        field_count = sum(len(c.fields) for c in contracts)
        return ExtractedFileFacts(
            file_path=file_record.path,
            language=file_record.language,
            content_hash=file_record.content_hash,
            symbols=tuple(symbols), imports=tuple(imports), calls=tuple(calls), routes=tuple(routes), contracts=tuple(contracts),
            stats=ExtractionStats(len(symbols), len(imports), len(calls), len(routes), len(contracts), field_count, len(warnings)),
            warnings=tuple(warnings),
        )
