from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional, Set, Tuple

import networkx as nx

from app.parsers.base import FileParseResult, ParsedImport, ParsedSymbol, make_symbol_uid


@dataclass
class ResolvedEdge:
    source_uid: str
    target_uid: str
    edge_type: str  # IMPORTS | CALLS | INHERITS | IMPLEMENTS | USES | EXPOSES_API | ACCESSES_MODEL | TESTS
    confidence: str  # confirmed | probable | unresolved
    evidence: str
    source_file: str
    source_line: int
    metadata: Dict = field(default_factory=dict)


@dataclass
class BuiltDependencyGraph:
    symbols_by_uid: Dict[str, ParsedSymbol]
    edges: List[ResolvedEdge]
    nx_graph: nx.DiGraph
    unresolved_imports: List[Dict] = field(default_factory=list)


def _python_module_candidates(file_path: str) -> List[str]:
    p = PurePosixPath(file_path)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    candidates: List[str] = []
    for start in range(len(parts)):
        mod = ".".join(parts[start:])
        if mod:
            candidates.append(mod)
    return candidates


def _resolve_python_import(
    imp: ParsedImport,
    all_files: Set[str],
    py_mod_index: Dict[str, str],
) -> Optional[str]:
    if imp.is_relative:
        base_dir = PurePosixPath(imp.source_file).parent
        # level=1 -> same dir; level=2 -> parent dir, etc.
        for _ in range(max(imp.relative_level - 1, 0)):
            base_dir = base_dir.parent
        mod_rel = imp.module_specifier.replace(".", "/") if imp.module_specifier else ""
        candidates = []
        if mod_rel:
            candidates.append(str(base_dir / f"{mod_rel}.py"))
            candidates.append(str(base_dir / mod_rel / "__init__.py"))
        else:
            for name in imp.imported_names:
                candidates.append(str(base_dir / f"{name}.py"))
                candidates.append(str(base_dir / name / "__init__.py"))
        for cand in candidates:
            norm = str(PurePosixPath(cand)).lstrip("./")
            if norm in all_files:
                return norm
        return None

    spec = imp.module_specifier
    if spec in py_mod_index:
        return py_mod_index[spec]
    # Check `from pkg.mod import submod` where submod is a module file
    for name in imp.imported_names:
        sub = f"{spec}.{name}" if spec else name
        if sub in py_mod_index:
            return py_mod_index[sub]
    return None


def _resolve_js_ts_import(
    imp: ParsedImport,
    all_files: Set[str],
) -> Optional[str]:
    spec = imp.module_specifier
    exts = ["", ".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js", "/index.jsx"]

    if spec.startswith("."):
        base_dir = PurePosixPath(imp.source_file).parent
        raw_target = (base_dir / spec).as_posix()
        # Normalize '..' segments manually on PurePosixPath parts
        parts: List[str] = []
        for part in raw_target.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if parts:
                    parts.pop()
            else:
                parts.append(part)
        joined = "/".join(parts)
        for ext in exts:
            cand = f"{joined}{ext}"
            if cand in all_files:
                return cand
        return None

    # Common alias like @/services/api -> src/services/api
    if spec.startswith("@/"):
        stripped = spec[2:]
        for prefix in ("src/", "frontend/src/", ""):
            for ext in exts:
                cand = f"{prefix}{stripped}{ext}"
                if cand in all_files:
                    return cand
    return None


def _resolve_java_import(
    imp: ParsedImport,
    java_fqcn_index: Dict[str, str],
) -> Optional[str]:
    spec = imp.module_specifier
    if spec in java_fqcn_index:
        return java_fqcn_index[spec]
    return None


def build_dependency_graph(parse_results: List[FileParseResult]) -> BuiltDependencyGraph:
    symbols_by_uid: Dict[str, ParsedSymbol] = {}
    file_symbol_uids: Dict[str, str] = {}
    symbols_by_file: Dict[str, List[ParsedSymbol]] = {}
    symbols_by_file_and_name: Dict[Tuple[str, str], ParsedSymbol] = {}
    class_by_name_in_file: Dict[Tuple[str, str], ParsedSymbol] = {}
    global_classes_by_name: Dict[str, List[ParsedSymbol]] = {}
    all_files: Set[str] = set()

    py_mod_index: Dict[str, str] = {}
    java_fqcn_index: Dict[str, str] = {}

    for pr in parse_results:
        all_files.add(pr.file_path)
        symbols_by_file.setdefault(pr.file_path, [])
        if pr.language == "Python":
            for mod in _python_module_candidates(pr.file_path):
                py_mod_index.setdefault(mod, pr.file_path)
        elif pr.language == "Java" and pr.package_name:
            for sym in pr.symbols:
                if sym.symbol_type in ("class", "db_model"):
                    java_fqcn_index[f"{pr.package_name}.{sym.name}"] = pr.file_path

        for sym in pr.symbols:
            uid = sym.symbol_uid
            symbols_by_uid[uid] = sym
            symbols_by_file[pr.file_path].append(sym)
            symbols_by_file_and_name[(pr.file_path, sym.qualified_name)] = sym
            symbols_by_file_and_name.setdefault((pr.file_path, sym.name), sym)
            if sym.symbol_type == "file":
                file_symbol_uids[pr.file_path] = uid
            if sym.symbol_type in ("class", "db_model"):
                class_by_name_in_file[(pr.file_path, sym.name)] = sym
                global_classes_by_name.setdefault(sym.name, []).append(sym)

    edges: List[ResolvedEdge] = []
    seen_edges: Set[Tuple[str, str, str]] = set()
    unresolved_imports: List[Dict] = []

    def add_edge(edge: ResolvedEdge) -> None:
        key = (edge.source_uid, edge.target_uid, edge.edge_type)
        if edge.source_uid == edge.target_uid:
            return
        if key not in seen_edges:
            seen_edges.add(key)
            edges.append(edge)

    # Track resolved imported files & imported symbols per source_file
    file_imported_targets: Dict[str, Set[str]] = {}
    # (source_file, local_name_or_alias) -> target_file
    imported_symbol_bindings: Dict[Tuple[str, str], Tuple[str, str]] = {}

    # 1. Resolve IMPORTS and structural EXPOSES_API / USES / ACCESSES_MODEL
    for pr in parse_results:
        src_file_uid = file_symbol_uids.get(pr.file_path)
        if not src_file_uid:
            continue

        # Connect API endpoints to their file and handler functions
        for sym in pr.symbols:
            if sym.symbol_type == "api_endpoint":
                add_edge(
                    ResolvedEdge(
                        source_uid=src_file_uid,
                        target_uid=sym.symbol_uid,
                        edge_type="EXPOSES_API",
                        confidence="confirmed",
                        evidence=f"API endpoint {sym.name} declared in {pr.file_path}:{sym.start_line}",
                        source_file=pr.file_path,
                        source_line=sym.start_line,
                    )
                )
                handler_qname = sym.metadata.get("handler")
                if handler_qname:
                    handler_sym = symbols_by_file_and_name.get((pr.file_path, handler_qname))
                    if handler_sym:
                        add_edge(
                            ResolvedEdge(
                                source_uid=sym.symbol_uid,
                                target_uid=handler_sym.symbol_uid,
                                edge_type="CALLS",
                                confidence="confirmed",
                                evidence=f"Endpoint {sym.name} routes to handler {handler_qname}",
                                source_file=pr.file_path,
                                source_line=sym.start_line,
                            )
                        )

        # Resolve imports
        for imp in pr.imports:
            target_file: Optional[str] = None
            if pr.language == "Python":
                target_file = _resolve_python_import(imp, all_files, py_mod_index)
            elif pr.language in ("JavaScript", "TypeScript"):
                target_file = _resolve_js_ts_import(imp, all_files)
            elif pr.language == "Java":
                target_file = _resolve_java_import(imp, java_fqcn_index)

            if target_file and target_file in file_symbol_uids:
                tgt_file_uid = file_symbol_uids[target_file]
                file_imported_targets.setdefault(pr.file_path, set()).add(target_file)
                add_edge(
                    ResolvedEdge(
                        source_uid=src_file_uid,
                        target_uid=tgt_file_uid,
                        edge_type="IMPORTS",
                        confidence="confirmed",
                        evidence=imp.raw_statement or f"imports {imp.module_specifier}",
                        source_file=pr.file_path,
                        source_line=imp.line,
                    )
                )

                # Bind imported names to target symbols if present
                for local_name, orig_name in (
                    imp.aliases.items() if imp.aliases else [(n, n) for n in imp.imported_names]
                ):
                    imported_symbol_bindings[(pr.file_path, local_name)] = (target_file, orig_name)
                    target_sym = symbols_by_file_and_name.get((target_file, orig_name))
                    if target_sym:
                        edge_type = (
                            "ACCESSES_MODEL" if target_sym.symbol_type == "db_model" else "USES"
                        )
                        add_edge(
                            ResolvedEdge(
                                source_uid=src_file_uid,
                                target_uid=target_sym.symbol_uid,
                                edge_type=edge_type,
                                confidence="confirmed",
                                evidence=f"{pr.file_path}:{imp.line} imports {orig_name} from {target_file}",
                                source_file=pr.file_path,
                                source_line=imp.line,
                            )
                        )
                # Also bind module stem for `import module` or `import * as mod`
                mod_tail = imp.module_specifier.split(".")[-1].split("/")[-1]
                if mod_tail:
                    imported_symbol_bindings.setdefault(
                        (pr.file_path, mod_tail), (target_file, mod_tail)
                    )
            else:
                if imp.is_relative or imp.module_specifier.startswith("@/"):
                    unresolved_imports.append(
                        {
                            "source_file": pr.file_path,
                            "line": imp.line,
                            "specifier": imp.module_specifier,
                            "reason": "Target internal module could not be resolved statically.",
                        }
                    )

    # 2. Resolve INHERITS and IMPLEMENTS
    for pr in parse_results:
        imported_files = file_imported_targets.get(pr.file_path, set())
        for inh in pr.inheritances:
            cls_sym = symbols_by_file_and_name.get((pr.file_path, inh.class_qualified_name))
            if not cls_sym:
                continue
            target_sym = class_by_name_in_file.get((pr.file_path, inh.base_name))
            confidence = "confirmed"
            if not target_sym:
                # Check imported files first
                for imp_file in imported_files:
                    cand = class_by_name_in_file.get((imp_file, inh.base_name))
                    if cand:
                        target_sym = cand
                        break
            if not target_sym:
                cands = global_classes_by_name.get(inh.base_name, [])
                if len(cands) == 1:
                    target_sym = cands[0]
                    confidence = "probable"
            if target_sym:
                add_edge(
                    ResolvedEdge(
                        source_uid=cls_sym.symbol_uid,
                        target_uid=target_sym.symbol_uid,
                        edge_type=inh.relation_type,
                        confidence=confidence,
                        evidence=f"{inh.class_qualified_name} {inh.relation_type.lower()} {inh.base_name}",
                        source_file=pr.file_path,
                        source_line=inh.line,
                    )
                )

    # 3. Resolve CALLS & TESTS & ACCESSES_MODEL from call expressions
    for pr in parse_results:
        src_file_uid = file_symbol_uids.get(pr.file_path)
        imported_files = file_imported_targets.get(pr.file_path, set())

        for call in pr.calls:
            caller_sym = symbols_by_file_and_name.get(
                (pr.file_path, call.caller_qualified_name)
            )
            caller_uid = caller_sym.symbol_uid if caller_sym else src_file_uid
            if not caller_uid:
                continue

            target_sym: Optional[ParsedSymbol] = None
            confidence = "confirmed"

            # Case A: self.method() / this.method() inside a class
            if call.qualifier in ("self", "this") and "." in call.caller_qualified_name:
                cls_name = call.caller_qualified_name.split(".")[0]
                target_sym = symbols_by_file_and_name.get(
                    (pr.file_path, f"{cls_name}.{call.callee_name}")
                )

            # Case B: qualifier matches an imported module or object (e.g., payment_service.process_payment)
            if not target_sym and call.qualifier:
                root_qual = call.qualifier.split(".")[0]
                binding = imported_symbol_bindings.get((pr.file_path, root_qual))
                if binding:
                    tgt_file, _ = binding
                    target_sym = symbols_by_file_and_name.get((tgt_file, call.callee_name))
                else:
                    # Check if qualifier matches an imported file stem or class name in imported files
                    for imp_file in imported_files:
                        if Path(imp_file).stem.lower() == root_qual.lower():
                            target_sym = symbols_by_file_and_name.get((imp_file, call.callee_name))
                            if target_sym:
                                confidence = "probable"
                                break
                        # e.g. service_instance.method() where only one imported file defines that method
                    if not target_sym:
                        matched_in_imports: List[ParsedSymbol] = []
                        for imp_file in imported_files:
                            cand = symbols_by_file_and_name.get((imp_file, call.callee_name))
                            if cand:
                                matched_in_imports.append(cand)
                        if len(matched_in_imports) == 1:
                            target_sym = matched_in_imports[0]
                            confidence = "probable"

            # Case C: Direct call `foo()` -> imported symbol binding or same-file definition
            if not target_sym and not call.qualifier:
                binding = imported_symbol_bindings.get((pr.file_path, call.callee_name))
                if binding:
                    tgt_file, orig_name = binding
                    target_sym = symbols_by_file_and_name.get((tgt_file, orig_name))
                if not target_sym:
                    target_sym = symbols_by_file_and_name.get((pr.file_path, call.callee_name))

            if target_sym:
                if caller_sym and caller_sym.symbol_type == "test_case":
                    edge_type = "TESTS"
                elif target_sym.symbol_type == "db_model":
                    edge_type = "ACCESSES_MODEL"
                else:
                    edge_type = "CALLS"

                add_edge(
                    ResolvedEdge(
                        source_uid=caller_uid,
                        target_uid=target_sym.symbol_uid,
                        edge_type=edge_type,
                        confidence=confidence,
                        evidence=call.evidence or f"{call.caller_qualified_name} -> {call.callee_name}",
                        source_file=pr.file_path,
                        source_line=call.line,
                    )
                )

        # If a test file imports a production file, connect test cases in that file with TESTS (probable) if no direct call edge was resolved
        if any(s.symbol_type == "test_case" for s in pr.symbols):
            test_syms = [s for s in pr.symbols if s.symbol_type == "test_case"]
            for imp_file in imported_files:
                imp_file_uid = file_symbol_uids.get(imp_file)
                if not imp_file_uid:
                    continue
                for ts in test_syms:
                    # Connect test_case -> imported file only if it doesn't already have a confirmed TESTS edge into that file
                    has_confirmed = any(
                        e.source_uid == ts.symbol_uid
                        and e.edge_type == "TESTS"
                        and symbols_by_uid.get(e.target_uid, ts).file_path == imp_file
                        for e in edges
                    )
                    if not has_confirmed:
                        add_edge(
                            ResolvedEdge(
                                source_uid=ts.symbol_uid,
                                target_uid=imp_file_uid,
                                edge_type="TESTS",
                                confidence="probable",
                                evidence=f"Test file {pr.file_path} imports {imp_file}",
                                source_file=pr.file_path,
                                source_line=ts.start_line,
                            )
                        )

    # 4. Construct NetworkX DiGraph
    g = nx.DiGraph()
    for uid, sym in symbols_by_uid.items():
        g.add_node(
            uid,
            name=sym.name,
            qualified_name=sym.qualified_name,
            symbol_type=sym.symbol_type,
            file_path=sym.file_path,
            start_line=sym.start_line,
            end_line=sym.end_line,
        )
    for edge in edges:
        if g.has_edge(edge.source_uid, edge.target_uid):
            existing = g[edge.source_uid][edge.target_uid]
            existing["edge_types"].add(edge.edge_type)
        else:
            g.add_edge(
                edge.source_uid,
                edge.target_uid,
                edge_type=edge.edge_type,
                edge_types={edge.edge_type},
                confidence=edge.confidence,
                evidence=edge.evidence,
                source_file=edge.source_file,
                source_line=edge.source_line,
            )

    return BuiltDependencyGraph(
        symbols_by_uid=symbols_by_uid,
        edges=edges,
        nx_graph=g,
        unresolved_imports=unresolved_imports,
    )
