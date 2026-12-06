from __future__ import annotations

import ast
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import tree_sitter_python
from tree_sitter import Language, Parser

from app.parsers.base import (
    FileParseResult,
    ParsedCall,
    ParsedImport,
    ParsedInheritance,
    ParsedSymbol,
)

_PY_TS_PARSER = Parser(Language(tree_sitter_python.language()))

HTTP_METHODS = {"get", "post", "put", "delete", "patch", "options", "head", "route", "api_route"}
DB_MODEL_BASES = {"Base", "DeclarativeBase", "Model", "SQLModel", "db.Model", "models.Model"}


def _unparse_safe(node: Optional[ast.AST]) -> str:
    if node is None:
        return ""
    try:
        return ast.unparse(node)
    except Exception:
        return ""


def _format_func_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    args: List[str] = []
    for arg in node.args.args:
        ann = f": {_unparse_safe(arg.annotation)}" if arg.annotation else ""
        args.append(f"{arg.arg}{ann}")
    if node.args.vararg:
        args.append(f"*{node.args.vararg.arg}")
    for arg in node.args.kwonlyargs:
        ann = f": {_unparse_safe(arg.annotation)}" if arg.annotation else ""
        args.append(f"{arg.arg}{ann}")
    if node.args.kwarg:
        args.append(f"**{node.args.kwarg.arg}")
    ret = f" -> {_unparse_safe(node.returns)}" if node.returns else ""
    return f"{prefix}{node.name}({', '.join(args)}){ret}"


def _extract_attr_chain(node: ast.AST) -> Tuple[Optional[str], str]:
    """Return (qualifier_chain, terminal_name) for ast.Name or ast.Attribute."""
    if isinstance(node, ast.Name):
        return None, node.id
    if isinstance(node, ast.Attribute):
        parts: List[str] = [node.attr]
        cur = node.value
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
            parts.reverse()
            return ".".join(parts[:-1]), parts[-1]
        if isinstance(cur, ast.Call):
            _, inner_name = _extract_attr_chain(cur.func)
            parts.append(f"{inner_name}()")
            parts.reverse()
            return ".".join(parts[:-1]), parts[-1]
    return None, ""


class _PythonVisitor(ast.NodeVisitor):
    def __init__(self, file_path: str, is_test_file: bool, result: FileParseResult) -> None:
        self.file_path = file_path
        self.is_test_file = is_test_file
        self.result = result
        self.scope_stack: List[str] = []
        self.class_stack: List[str] = []
        self.seen_frameworks: Set[str] = set()

    def _current_scope(self) -> str:
        return ".".join(self.scope_stack) if self.scope_stack else Path(self.file_path).stem

    def _add_fw(self, name: str, category: str) -> None:
        if name not in self.seen_frameworks:
            self.seen_frameworks.add(name)
            self.result.detected_frameworks.append(
                {
                    "name": name,
                    "category": category,
                    "language": "Python",
                    "confidence": "confirmed",
                    "evidence_file": self.file_path,
                }
            )

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            mod = alias.name
            local_name = alias.asname or mod.split(".")[0]
            self.result.imports.append(
                ParsedImport(
                    source_file=self.file_path,
                    module_specifier=mod,
                    imported_names=[mod],
                    aliases={local_name: mod},
                    is_relative=False,
                    relative_level=0,
                    line=node.lineno,
                    raw_statement=f"import {mod}",
                )
            )
            self._check_framework_import(mod)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        mod = node.module or ""
        imported = [alias.name for alias in node.names]
        aliases = {(alias.asname or alias.name): alias.name for alias in node.names}
        self.result.imports.append(
            ParsedImport(
                source_file=self.file_path,
                module_specifier=mod,
                imported_names=imported,
                aliases=aliases,
                is_relative=node.level > 0,
                relative_level=node.level,
                line=node.lineno,
                raw_statement=_unparse_safe(node),
            )
        )
        self._check_framework_import(mod)

    def _check_framework_import(self, mod: str) -> None:
        top = (mod or "").split(".")[0].lower()
        mapping = {
            "fastapi": ("FastAPI", "web"),
            "flask": ("Flask", "web"),
            "django": ("Django", "web"),
            "sqlalchemy": ("SQLAlchemy", "orm"),
            "pydantic": ("Pydantic", "other"),
            "pytest": ("Pytest", "test"),
            "unittest": ("unittest", "test"),
            "celery": ("Celery", "other"),
        }
        if top in mapping:
            self._add_fw(*mapping[top])

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.scope_stack.append(node.name)
        qname = ".".join(self.scope_stack)
        bases = [_unparse_safe(b) for b in node.bases if _unparse_safe(b)]
        end_line = getattr(node, "end_lineno", node.lineno) or node.lineno

        is_db_model = any(b in DB_MODEL_BASES or b.endswith("Model") or b.endswith("Base") for b in bases)
        if not is_db_model:
            for stmt in node.body:
                if isinstance(stmt, ast.Assign):
                    for t in stmt.targets:
                        if isinstance(t, ast.Name) and t.id == "__tablename__":
                            is_db_model = True

        sym_type = "db_model" if is_db_model else "class"
        self.result.symbols.append(
            ParsedSymbol(
                name=node.name,
                qualified_name=qname,
                symbol_type=sym_type,
                file_path=self.file_path,
                start_line=node.lineno,
                end_line=end_line,
                signature=f"class {node.name}({', '.join(bases)})" if bases else f"class {node.name}",
                metadata={"bases": bases},
            )
        )
        for base in bases:
            clean_base = base.split("[")[0].strip()
            self.result.inheritances.append(
                ParsedInheritance(
                    source_file=self.file_path,
                    class_qualified_name=qname,
                    base_name=clean_base,
                    relation_type="INHERITS",
                    line=node.lineno,
                )
            )

        self.class_stack.append(node.name)
        self.generic_visit(node)
        self.class_stack.pop()
        self.scope_stack.pop()

    def _visit_function_like(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        in_class = len(self.class_stack) > 0
        self.scope_stack.append(node.name)
        qname = ".".join(self.scope_stack)
        end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
        sig = _format_func_signature(node)

        is_test_case = self.is_test_file and node.name.startswith("test_")
        sym_type = "test_case" if is_test_case else ("method" if in_class else "function")

        decorators = [_unparse_safe(d) for d in node.decorator_list]
        self.result.symbols.append(
            ParsedSymbol(
                name=node.name,
                qualified_name=qname,
                symbol_type=sym_type,
                file_path=self.file_path,
                start_line=node.lineno,
                end_line=end_line,
                signature=sig,
                metadata={"decorators": decorators, "is_async": isinstance(node, ast.AsyncFunctionDef)},
            )
        )

        # Detect FastAPI / Flask route decorators
        for dec in node.decorator_list:
            if isinstance(dec, ast.Call):
                qual, method_name = _extract_attr_chain(dec.func)
                if method_name.lower() in HTTP_METHODS and qual:
                    route_path = "/"
                    if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                        route_path = dec.args[0].value
                    http_verb = method_name.upper()
                    if http_verb == "ROUTE":
                        http_verb = "ROUTE"
                    endpoint_name = f"{http_verb} {route_path}"
                    self.result.symbols.append(
                        ParsedSymbol(
                            name=endpoint_name,
                            qualified_name=f"{endpoint_name}::{qname}",
                            symbol_type="api_endpoint",
                            file_path=self.file_path,
                            start_line=node.lineno,
                            end_line=end_line,
                            signature=f"{http_verb} {route_path} -> {qname}",
                            metadata={"http_method": http_verb, "path": route_path, "handler": qname},
                        )
                    )

        self.generic_visit(node)
        self.scope_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function_like(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function_like(node)

    def visit_Call(self, node: ast.Call) -> None:
        qualifier, callee = _extract_attr_chain(node.func)
        if callee:
            self.result.calls.append(
                ParsedCall(
                    source_file=self.file_path,
                    caller_qualified_name=self._current_scope(),
                    callee_name=callee,
                    qualifier=qualifier,
                    line=node.lineno,
                    evidence=_unparse_safe(node)[:180],
                )
            )
        self.generic_visit(node)


def _fallback_treesitter_python(file_path: str, content: str, err: str) -> FileParseResult:
    result = FileParseResult(
        file_path=file_path,
        language="Python",
        parse_status="partial",
        parse_error=f"Python AST SyntaxError ({err}); partial Tree-sitter recovery used.",
    )
    raw = content.encode("utf-8", errors="replace")
    tree = _PY_TS_PARSER.parse(raw)

    def walk(node):
        if node.type == "function_definition":
            name_node = node.child_by_field_name("name")
            if name_node:
                name = raw[name_node.start_byte : name_node.end_byte].decode("utf-8", errors="replace")
                result.symbols.append(
                    ParsedSymbol(
                        name=name,
                        qualified_name=name,
                        symbol_type="function",
                        file_path=file_path,
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=f"def {name}(...)",
                    )
                )
        elif node.type == "class_definition":
            name_node = node.child_by_field_name("name")
            if name_node:
                name = raw[name_node.start_byte : name_node.end_byte].decode("utf-8", errors="replace")
                result.symbols.append(
                    ParsedSymbol(
                        name=name,
                        qualified_name=name,
                        symbol_type="class",
                        file_path=file_path,
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=f"class {name}",
                    )
                )
        for child in node.children:
            walk(child)

    walk(tree.root_node)
    return result


def parse_python_file(file_path: str, content: str, is_test: bool = False) -> FileParseResult:
    module_name = Path(file_path).stem
    result = FileParseResult(file_path=file_path, language="Python", parse_status="parsed")
    lines = content.splitlines()
    result.symbols.append(
        ParsedSymbol(
            name=Path(file_path).name,
            qualified_name=file_path,
            symbol_type="file",
            file_path=file_path,
            start_line=1,
            end_line=max(len(lines), 1),
            signature=file_path,
            metadata={"module": module_name},
        )
    )
    try:
        tree = ast.parse(content, filename=file_path)
    except SyntaxError as exc:
        partial = _fallback_treesitter_python(file_path, content, str(exc))
        partial.symbols.insert(0, result.symbols[0])
        return partial

    visitor = _PythonVisitor(file_path=file_path, is_test_file=is_test, result=result)
    visitor.visit(tree)
    return result
