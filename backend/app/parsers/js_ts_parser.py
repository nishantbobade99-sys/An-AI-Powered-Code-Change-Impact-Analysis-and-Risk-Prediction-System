from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Set

import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from app.parsers.base import (
    FileParseResult,
    ParsedCall,
    ParsedImport,
    ParsedInheritance,
    ParsedSymbol,
)

_JS_PARSER = Parser(Language(tree_sitter_javascript.language()))
_TS_PARSER = Parser(Language(tree_sitter_typescript.language_typescript()))
_TSX_PARSER = Parser(Language(tree_sitter_typescript.language_tsx()))

HTTP_ROUTE_METHODS = {"get", "post", "put", "delete", "patch"}


def _node_text(raw: bytes, node: Optional[Node]) -> str:
    if node is None:
        return ""
    return raw[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _select_parser(file_path: str) -> tuple[Parser, str]:
    ext = Path(file_path).suffix.lower()
    if ext == ".tsx":
        return _TSX_PARSER, "TypeScript"
    if ext == ".ts":
        return _TS_PARSER, "TypeScript"
    if ext == ".jsx":
        return _JS_PARSER, "JavaScript"
    return _JS_PARSER, "JavaScript"


def parse_js_ts_file(file_path: str, content: str, is_test: bool = False) -> FileParseResult:
    parser, lang = _select_parser(file_path)
    raw = content.encode("utf-8", errors="replace")
    tree = parser.parse(raw)

    result = FileParseResult(file_path=file_path, language=lang, parse_status="parsed")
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
        )
    )

    seen_frameworks: Set[str] = set()

    def add_fw(name: str, category: str) -> None:
        if name not in seen_frameworks:
            seen_frameworks.add(name)
            result.detected_frameworks.append(
                {
                    "name": name,
                    "category": category,
                    "language": lang,
                    "confidence": "confirmed",
                    "evidence_file": file_path,
                }
            )

    scope_stack: List[str] = []

    def current_scope() -> str:
        return ".".join(scope_stack) if scope_stack else Path(file_path).stem

    def check_fw_specifier(spec: str) -> None:
        s = spec.lower()
        if s == "react" or s.startswith("react/"):
            add_fw("React", "frontend")
        elif s == "express":
            add_fw("Express", "web")
        elif s == "fastify":
            add_fw("Fastify", "web")
        elif s == "vitest":
            add_fw("Vitest", "test")
        elif s == "@jest/globals" or "jest" in s:
            add_fw("Jest", "test")
        elif s.startswith("next/"):
            add_fw("Next.js", "web")

    def walk(node: Node) -> None:
        ntype = node.type

        if ntype == "import_statement":
            src_node = node.child_by_field_name("source")
            spec = _node_text(raw, src_node).strip("'\"")
            if spec:
                stmt_text = _node_text(raw, node)
                imported: List[str] = []
                # Extract named/default identifiers inside import clause
                for m in re.finditer(r"\b([A-Za-z_$][A-Za-z0-9_$]*)\b", stmt_text.split(" from ")[0]):
                    ident = m.group(1)
                    if ident not in ("import", "type", "as", "default"):
                        imported.append(ident)
                result.imports.append(
                    ParsedImport(
                        source_file=file_path,
                        module_specifier=spec,
                        imported_names=imported,
                        is_relative=spec.startswith("."),
                        relative_level=1 if spec.startswith("./") else (2 if spec.startswith("../") else 0),
                        line=node.start_point[0] + 1,
                        raw_statement=stmt_text[:200],
                    )
                )
                check_fw_specifier(spec)

        elif ntype == "export_statement":
            txt = _node_text(raw, node)
            for m in re.finditer(r"\bexport\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let|var|interface|type)\s+([A-Za-z_$][A-Za-z0-9_$]*)", txt):
                result.exports.append(m.group(1))

        elif ntype in ("class_declaration", "abstract_class_declaration"):
            name_node = node.child_by_field_name("name")
            cname = _node_text(raw, name_node) or f"AnonymousClass@{node.start_point[0]+1}"
            scope_stack.append(cname)
            qname = ".".join(scope_stack)
            result.symbols.append(
                ParsedSymbol(
                    name=cname,
                    qualified_name=qname,
                    symbol_type="class",
                    file_path=file_path,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    signature=f"class {cname}",
                )
            )
            # Detect extends/implements in header text
            header = _node_text(raw, node).split("{", 1)[0]
            ext_m = re.search(r"\bextends\s+([A-Za-z0-9_$.]+)", header)
            if ext_m:
                result.inheritances.append(
                    ParsedInheritance(
                        source_file=file_path,
                        class_qualified_name=qname,
                        base_name=ext_m.group(1),
                        relation_type="INHERITS",
                        line=node.start_point[0] + 1,
                    )
                )
            imp_m = re.search(r"\bimplements\s+([A-Za-z0-9_$.\s,]+)", header)
            if imp_m:
                for iface in imp_m.group(1).split(","):
                    iface_clean = iface.strip()
                    if iface_clean:
                        result.inheritances.append(
                            ParsedInheritance(
                                source_file=file_path,
                                class_qualified_name=qname,
                                base_name=iface_clean,
                                relation_type="IMPLEMENTS",
                                line=node.start_point[0] + 1,
                            )
                        )
            for child in node.children:
                walk(child)
            scope_stack.pop()
            return

        elif ntype == "method_definition":
            name_node = node.child_by_field_name("name")
            mname = _node_text(raw, name_node)
            if mname:
                scope_stack.append(mname)
                qname = ".".join(scope_stack)
                params = _node_text(raw, node.child_by_field_name("parameters"))
                result.symbols.append(
                    ParsedSymbol(
                        name=mname,
                        qualified_name=qname,
                        symbol_type="method",
                        file_path=file_path,
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=f"{mname}{params or '()'}",
                    )
                )
                for child in node.children:
                    walk(child)
                scope_stack.pop()
                return

        elif ntype == "function_declaration":
            name_node = node.child_by_field_name("name")
            fname = _node_text(raw, name_node)
            if fname:
                scope_stack.append(fname)
                qname = ".".join(scope_stack)
                params = _node_text(raw, node.child_by_field_name("parameters"))
                result.symbols.append(
                    ParsedSymbol(
                        name=fname,
                        qualified_name=qname,
                        symbol_type="function",
                        file_path=file_path,
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=f"function {fname}{params or '()'}",
                    )
                )
                for child in node.children:
                    walk(child)
                scope_stack.pop()
                return

        elif ntype == "variable_declarator":
            name_node = node.child_by_field_name("name")
            val_node = node.child_by_field_name("value")
            if name_node and val_node and val_node.type in ("arrow_function", "function_expression"):
                vname = _node_text(raw, name_node)
                scope_stack.append(vname)
                qname = ".".join(scope_stack)
                params = _node_text(raw, val_node.child_by_field_name("parameters"))
                result.symbols.append(
                    ParsedSymbol(
                        name=vname,
                        qualified_name=qname,
                        symbol_type="function",
                        file_path=file_path,
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=f"const {vname} = {params or '()'} => ...",
                    )
                )
                for child in node.children:
                    walk(child)
                scope_stack.pop()
                return

        elif ntype == "call_expression":
            fn_node = node.child_by_field_name("function")
            fn_text = _node_text(raw, fn_node)
            args_node = node.child_by_field_name("arguments")
            args_text = _node_text(raw, args_node)
            line_no = node.start_point[0] + 1

            # CommonJS require('...')
            if fn_text == "require":
                m = re.search(r"""['"]([^'"]+)['"]""", args_text)
                if m:
                    spec = m.group(1)
                    result.imports.append(
                        ParsedImport(
                            source_file=file_path,
                            module_specifier=spec,
                            imported_names=[],
                            is_relative=spec.startswith("."),
                            line=line_no,
                            raw_statement=_node_text(raw, node)[:160],
                        )
                    )
                    check_fw_specifier(spec)

            # Jest / Vitest test blocks: it('...'), test('...')
            if is_test and fn_text in ("it", "test"):
                m = re.match(r"""^\(\s*['"`]([^'"`]+)['"`]""", args_text)
                test_title = m.group(1) if m else f"test@{line_no}"
                result.symbols.append(
                    ParsedSymbol(
                        name=test_title,
                        qualified_name=f"{current_scope()}.{test_title}",
                        symbol_type="test_case",
                        file_path=file_path,
                        start_line=line_no,
                        end_line=node.end_point[0] + 1,
                        signature=f"{fn_text}('{test_title}')",
                    )
                )

            # Express/Fastify API route detection: router.get('/users', ...)
            if "." in fn_text:
                parts = fn_text.split(".")
                qualifier = ".".join(parts[:-1])
                callee = parts[-1]
                if callee.lower() in HTTP_ROUTE_METHODS:
                    m = re.match(r"""^\(\s*['"`](/[^'"`]*)['"`]""", args_text)
                    if m:
                        route_path = m.group(1)
                        http_verb = callee.upper()
                        result.symbols.append(
                            ParsedSymbol(
                                name=f"{http_verb} {route_path}",
                                qualified_name=f"{http_verb} {route_path}::{current_scope()}",
                                symbol_type="api_endpoint",
                                file_path=file_path,
                                start_line=line_no,
                                end_line=node.end_point[0] + 1,
                                signature=f"{http_verb} {route_path}",
                                metadata={"http_method": http_verb, "path": route_path, "handler": current_scope()},
                            )
                        )
            else:
                qualifier = None
                callee = fn_text

            if callee and re.match(r"^[A-Za-z_$][A-Za-z0-9_$]*$", callee):
                result.calls.append(
                    ParsedCall(
                        source_file=file_path,
                        caller_qualified_name=current_scope(),
                        callee_name=callee,
                        qualifier=qualifier,
                        line=line_no,
                        evidence=_node_text(raw, node)[:160],
                    )
                )

        for child in node.children:
            walk(child)

    walk(tree.root_node)
    if tree.root_node.has_error:
        result.parse_status = "partial"
        result.parse_error = "Tree-sitter detected syntax error(s) in file; partial symbols extracted."
    return result
