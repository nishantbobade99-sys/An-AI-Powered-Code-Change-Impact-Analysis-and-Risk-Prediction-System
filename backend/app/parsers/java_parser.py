from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Set

import tree_sitter_java
from tree_sitter import Language, Node, Parser

from app.parsers.base import (
    FileParseResult,
    ParsedCall,
    ParsedImport,
    ParsedInheritance,
    ParsedSymbol,
)

_JAVA_PARSER = Parser(Language(tree_sitter_java.language()))

SPRING_MAPPING_ANNOTATIONS = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "DeleteMapping": "DELETE",
    "PatchMapping": "PATCH",
    "RequestMapping": "ROUTE",
}


def _node_text(raw: bytes, node: Optional[Node]) -> str:
    if node is None:
        return ""
    return raw[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def parse_java_file(file_path: str, content: str, is_test: bool = False) -> FileParseResult:
    raw = content.encode("utf-8", errors="replace")
    tree = _JAVA_PARSER.parse(raw)
    result = FileParseResult(file_path=file_path, language="Java", parse_status="parsed")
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
    class_stack: List[str] = []
    method_stack: List[str] = []
    class_base_route: str = ""

    def add_fw(name: str, category: str) -> None:
        if name not in seen_frameworks:
            seen_frameworks.add(name)
            result.detected_frameworks.append(
                {
                    "name": name,
                    "category": category,
                    "language": "Java",
                    "confidence": "confirmed",
                    "evidence_file": file_path,
                }
            )

    def current_scope() -> str:
        parts = class_stack + method_stack
        return ".".join(parts) if parts else Path(file_path).stem

    def walk(node: Node) -> None:
        nonlocal class_base_route
        ntype = node.type

        if ntype == "package_declaration":
            pkg = _node_text(raw, node).replace("package", "").replace(";", "").strip()
            result.package_name = pkg

        elif ntype == "import_declaration":
            stmt = _node_text(raw, node).replace("import", "").replace(";", "").strip()
            stmt_clean = stmt.replace("static ", "").strip()
            result.imports.append(
                ParsedImport(
                    source_file=file_path,
                    module_specifier=stmt_clean,
                    imported_names=[stmt_clean.split(".")[-1]],
                    is_relative=False,
                    line=node.start_point[0] + 1,
                    raw_statement=_node_text(raw, node)[:160],
                )
            )
            if "springframework" in stmt_clean:
                add_fw("Spring Boot / Spring", "web")
            elif "jakarta.persistence" in stmt_clean or "javax.persistence" in stmt_clean:
                add_fw("JPA / Hibernate", "orm")
            elif "org.junit" in stmt_clean or "junit.framework" in stmt_clean:
                add_fw("JUnit", "test")

        elif ntype in ("class_declaration", "interface_declaration", "record_declaration"):
            name_node = node.child_by_field_name("name")
            cname = _node_text(raw, name_node) or f"Class@{node.start_point[0]+1}"
            class_stack.append(cname)
            qname = ".".join(class_stack)

            header = _node_text(raw, node).split("{", 1)[0]
            is_entity = "@Entity" in header or "@Table" in header
            sym_type = "db_model" if is_entity else "class"
            rm_match = re.search(r"""@RequestMapping\s*\(\s*(?:value\s*=\s*)?["']([^"']+)["']""", header)
            prev_base_route = class_base_route
            if rm_match:
                class_base_route = rm_match.group(1)

            result.symbols.append(
                ParsedSymbol(
                    name=cname,
                    qualified_name=qname,
                    symbol_type=sym_type,
                    file_path=file_path,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    signature=f"{ntype.replace('_declaration', '')} {cname}",
                )
            )

            super_node = node.child_by_field_name("superclass")
            if super_node:
                base = _node_text(raw, super_node).replace("extends", "").strip()
                if base:
                    result.inheritances.append(
                        ParsedInheritance(
                            source_file=file_path,
                            class_qualified_name=qname,
                            base_name=base.split("<")[0].strip(),
                            relation_type="INHERITS",
                            line=node.start_point[0] + 1,
                        )
                    )
            iface_node = node.child_by_field_name("interfaces")
            if iface_node:
                iface_txt = _node_text(raw, iface_node).replace("implements", "")
                for part in iface_txt.split(","):
                    clean = part.split("<")[0].strip()
                    if clean:
                        result.inheritances.append(
                            ParsedInheritance(
                                source_file=file_path,
                                class_qualified_name=qname,
                                base_name=clean,
                                relation_type="IMPLEMENTS",
                                line=node.start_point[0] + 1,
                            )
                        )

            for child in node.children:
                walk(child)
            class_base_route = prev_base_route
            class_stack.pop()
            return

        elif ntype in ("method_declaration", "constructor_declaration"):
            name_node = node.child_by_field_name("name")
            mname = _node_text(raw, name_node)
            if mname:
                method_stack.append(mname)
                qname = current_scope()
                params = _node_text(raw, node.child_by_field_name("parameters"))
                header_text = _node_text(raw, node).split("{", 1)[0]
                is_junit_test = is_test and "@Test" in header_text
                sym_type = "test_case" if is_junit_test else "method"

                result.symbols.append(
                    ParsedSymbol(
                        name=mname,
                        qualified_name=qname,
                        symbol_type=sym_type,
                        file_path=file_path,
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        signature=f"{mname}{params or '()'}",
                    )
                )

                for ann, http_verb in SPRING_MAPPING_ANNOTATIONS.items():
                    m = re.search(rf"""@{ann}(?:\s*\(\s*(?:value\s*=\s*)?["']([^"']*)["']\s*\))?""", header_text)
                    if m:
                        sub_path = m.group(1) or ""
                        full_path = f"{class_base_route.rstrip('/')}/{sub_path.lstrip('/')}".rstrip("/") or "/"
                        result.symbols.append(
                            ParsedSymbol(
                                name=f"{http_verb} {full_path}",
                                qualified_name=f"{http_verb} {full_path}::{qname}",
                                symbol_type="api_endpoint",
                                file_path=file_path,
                                start_line=node.start_point[0] + 1,
                                end_line=node.end_point[0] + 1,
                                signature=f"{http_verb} {full_path} -> {qname}",
                                metadata={"http_method": http_verb, "path": full_path, "handler": qname},
                            )
                        )

                for child in node.children:
                    walk(child)
                method_stack.pop()
                return

        elif ntype == "method_invocation":
            name_node = node.child_by_field_name("name")
            obj_node = node.child_by_field_name("object")
            callee = _node_text(raw, name_node)
            qualifier = _node_text(raw, obj_node) if obj_node else None
            if callee:
                result.calls.append(
                    ParsedCall(
                        source_file=file_path,
                        caller_qualified_name=current_scope(),
                        callee_name=callee,
                        qualifier=qualifier,
                        line=node.start_point[0] + 1,
                        evidence=_node_text(raw, node)[:160],
                    )
                )

        for child in node.children:
            walk(child)

    walk(tree.root_node)
    if tree.root_node.has_error:
        result.parse_status = "partial"
        result.parse_error = "Tree-sitter detected syntax error(s) in Java file; partial symbols extracted."
    return result
