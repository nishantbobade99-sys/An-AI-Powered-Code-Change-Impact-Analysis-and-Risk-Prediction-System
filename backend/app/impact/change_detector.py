from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from app.analyzers.scanner import ScannedFile, scan_project_directory
from app.parsers.base import FileParseResult, make_symbol_uid
from app.parsers.registry import parse_scanned_file
from app.utils.files import normalize_rel_path, safe_read_text


@dataclass
class ChangedFileDelta:
    file_path: str
    change_type: str  # added | modified | deleted | renamed
    previous_path: Optional[str] = None
    lines_added: int = 0
    lines_deleted: int = 0
    diff_text: str = ""
    before_lines: List[str] = field(default_factory=list)
    after_lines: List[str] = field(default_factory=list)


@dataclass
class ChangedSymbolDelta:
    file_path: str
    symbol_uid: str
    symbol_name: str
    symbol_type: str
    change_type: str  # added | modified | deleted
    lines_added: int
    lines_deleted: int
    before_signature: Optional[str] = None
    after_signature: Optional[str] = None
    details: Dict = field(default_factory=dict)


@dataclass
class ChangeDetectionResult:
    changed_files: List[ChangedFileDelta] = field(default_factory=list)
    changed_symbols: List[ChangedSymbolDelta] = field(default_factory=list)
    changed_imports: List[Dict] = field(default_factory=list)
    api_changes: List[Dict] = field(default_factory=list)
    db_schema_changes: List[Dict] = field(default_factory=list)
    summary: Dict = field(default_factory=dict)


def _compute_line_diff(before_text: str, after_text: str, file_path: str) -> Tuple[int, int, str]:
    before_lines = before_text.splitlines()
    after_lines = after_text.splitlines()
    diff_iter = list(
        difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
            lineterm="",
            n=3,
        )
    )
    added = 0
    deleted = 0
    for line in diff_iter:
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            deleted += 1
    return added, deleted, "\n".join(diff_iter[:400])


def _extract_changed_line_numbers(diff_text: str) -> Set[int]:
    """Return 1-based line numbers touched in the 'after' (head) file from unified diff hunks."""
    changed_lines: Set[int] = set()
    cur_new = 0
    for line in diff_text.splitlines():
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if m:
            cur_new = int(m.group(1))
            continue
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            changed_lines.add(cur_new)
            cur_new += 1
        elif line.startswith("-"):
            changed_lines.add(max(cur_new, 1))
        elif line.startswith(" "):
            cur_new += 1
    return changed_lines


def _compare_file_symbols(
    file_path: str,
    before_pr: Optional[FileParseResult],
    after_pr: Optional[FileParseResult],
    touched_lines: Set[int],
    file_added: int,
    file_deleted: int,
) -> Tuple[List[ChangedSymbolDelta], List[Dict], List[Dict], List[Dict]]:
    symbol_deltas: List[ChangedSymbolDelta] = []
    changed_imports: List[Dict] = []
    api_changes: List[Dict] = []
    db_changes: List[Dict] = []

    before_syms = {s.symbol_uid: s for s in (before_pr.symbols if before_pr else []) if s.symbol_type != "file"}
    after_syms = {s.symbol_uid: s for s in (after_pr.symbols if after_pr else []) if s.symbol_type != "file"}

    for uid, asym in after_syms.items():
        if uid not in before_syms:
            delta = ChangedSymbolDelta(
                file_path=file_path,
                symbol_uid=uid,
                symbol_name=asym.qualified_name,
                symbol_type=asym.symbol_type,
                change_type="added",
                lines_added=max(asym.end_line - asym.start_line + 1, 1),
                lines_deleted=0,
                before_signature=None,
                after_signature=asym.signature,
            )
            symbol_deltas.append(delta)
            if asym.symbol_type == "api_endpoint":
                api_changes.append({"file": file_path, "endpoint": asym.name, "change": "added"})
            elif asym.symbol_type == "db_model":
                db_changes.append({"file": file_path, "model": asym.name, "change": "added"})
        else:
            bsym = before_syms[uid]
            sig_changed = bsym.signature != asym.signature
            body_touched = any(asym.start_line <= ln <= asym.end_line for ln in touched_lines)
            if sig_changed or body_touched:
                delta = ChangedSymbolDelta(
                    file_path=file_path,
                    symbol_uid=uid,
                    symbol_name=asym.qualified_name,
                    symbol_type=asym.symbol_type,
                    change_type="modified",
                    lines_added=file_added,
                    lines_deleted=file_deleted,
                    before_signature=bsym.signature,
                    after_signature=asym.signature,
                    details={"signature_changed": sig_changed},
                )
                symbol_deltas.append(delta)
                if asym.symbol_type == "api_endpoint" or sig_changed:
                    if asym.symbol_type == "api_endpoint":
                        api_changes.append({"file": file_path, "endpoint": asym.name, "change": "modified"})
                if asym.symbol_type == "db_model":
                    db_changes.append({"file": file_path, "model": asym.name, "change": "modified"})

    for uid, bsym in before_syms.items():
        if uid not in after_syms:
            delta = ChangedSymbolDelta(
                file_path=file_path,
                symbol_uid=uid,
                symbol_name=bsym.qualified_name,
                symbol_type=bsym.symbol_type,
                change_type="deleted",
                lines_added=0,
                lines_deleted=max(bsym.end_line - bsym.start_line + 1, 1),
                before_signature=bsym.signature,
                after_signature=None,
            )
            symbol_deltas.append(delta)
            if bsym.symbol_type == "api_endpoint":
                api_changes.append({"file": file_path, "endpoint": bsym.name, "change": "deleted"})
            elif bsym.symbol_type == "db_model":
                db_changes.append({"file": file_path, "model": bsym.name, "change": "deleted"})

    # Check import changes
    before_imps = {i.module_specifier for i in (before_pr.imports if before_pr else [])}
    after_imps = {i.module_specifier for i in (after_pr.imports if after_pr else [])}
    for imp in sorted(after_imps - before_imps):
        changed_imports.append({"file": file_path, "module": imp, "change": "added"})
    for imp in sorted(before_imps - after_imps):
        changed_imports.append({"file": file_path, "module": imp, "change": "removed"})

    # If no symbol-level delta was found in a modified file, record the file symbol itself
    if not symbol_deltas and (file_added > 0 or file_deleted > 0):
        symbol_deltas.append(
            ChangedSymbolDelta(
                file_path=file_path,
                symbol_uid=make_symbol_uid(file_path, "file", file_path),
                symbol_name=Path(file_path).name,
                symbol_type="file",
                change_type="modified",
                lines_added=file_added,
                lines_deleted=file_deleted,
            )
        )

    return symbol_deltas, changed_imports, api_changes, db_changes


def detect_changes_between_directories(
    base_root: Path,
    head_root: Path,
    ignored_dirs: Optional[List[str]] = None,
) -> ChangeDetectionResult:
    base_scan = scan_project_directory(base_root, ignored_dirs=ignored_dirs)
    head_scan = scan_project_directory(head_root, ignored_dirs=ignored_dirs)

    base_map: Dict[str, ScannedFile] = {f.rel_path: f for f in base_scan.files}
    head_map: Dict[str, ScannedFile] = {f.rel_path: f for f in head_scan.files}

    # Detect potential renames by identical file_hash between deleted and added
    deleted_paths = [p for p in base_map if p not in head_map]
    added_paths = [p for p in head_map if p not in base_map]
    renamed_pairs: List[Tuple[str, str]] = []
    deleted_by_hash = {base_map[p].file_hash: p for p in deleted_paths}
    matched_deleted: Set[str] = set()
    matched_added: Set[str] = set()
    for ap in added_paths:
        ah = head_map[ap].file_hash
        if ah in deleted_by_hash and deleted_by_hash[ah] not in matched_deleted:
            old_p = deleted_by_hash[ah]
            renamed_pairs.append((old_p, ap))
            matched_deleted.add(old_p)
            matched_added.add(ap)

    result = ChangeDetectionResult()

    # Added files
    for ap in sorted(added_paths):
        if ap in matched_added:
            continue
        hf = head_map[ap]
        text = hf.content or ""
        added, deleted, diff_txt = _compute_line_diff("", text, ap)
        result.changed_files.append(
            ChangedFileDelta(
                file_path=ap,
                change_type="added",
                lines_added=added,
                lines_deleted=deleted,
                diff_text=diff_txt,
                before_lines=[],
                after_lines=text.splitlines()[:300],
            )
        )
        after_pr = parse_scanned_file(hf)
        syms, imps, apis, dbs = _compare_file_symbols(
            ap, None, after_pr, set(range(1, hf.line_count + 2)), added, deleted
        )
        result.changed_symbols.extend(syms)
        result.changed_imports.extend(imps)
        result.api_changes.extend(apis)
        result.db_schema_changes.extend(dbs)

    # Deleted files
    for dp in sorted(deleted_paths):
        if dp in matched_deleted:
            continue
        bf = base_map[dp]
        text = bf.content or ""
        added, deleted, diff_txt = _compute_line_diff(text, "", dp)
        result.changed_files.append(
            ChangedFileDelta(
                file_path=dp,
                change_type="deleted",
                lines_added=added,
                lines_deleted=deleted,
                diff_text=diff_txt,
                before_lines=text.splitlines()[:300],
                after_lines=[],
            )
        )
        before_pr = parse_scanned_file(bf)
        syms, imps, apis, dbs = _compare_file_symbols(dp, before_pr, None, set(), added, deleted)
        result.changed_symbols.extend(syms)
        result.changed_imports.extend(imps)
        result.api_changes.extend(apis)
        result.db_schema_changes.extend(dbs)

    # Renamed files
    for old_p, new_p in renamed_pairs:
        hf = head_map[new_p]
        result.changed_files.append(
            ChangedFileDelta(
                file_path=new_p,
                previous_path=old_p,
                change_type="renamed",
                lines_added=0,
                lines_deleted=0,
                diff_text=f"Renamed {old_p} -> {new_p}",
            )
        )
        result.changed_symbols.append(
            ChangedSymbolDelta(
                file_path=new_p,
                symbol_uid=make_symbol_uid(new_p, "file", new_p),
                symbol_name=Path(new_p).name,
                symbol_type="file",
                change_type="modified",
                lines_added=0,
                lines_deleted=0,
                before_signature=old_p,
                after_signature=new_p,
            )
        )

    # Modified files
    for path in sorted(set(base_map.keys()) & set(head_map.keys())):
        bf = base_map[path]
        hf = head_map[path]
        if bf.file_hash == hf.file_hash:
            continue
        btext = bf.content or ""
        htext = hf.content or ""
        added, deleted, diff_txt = _compute_line_diff(btext, htext, path)
        touched_lines = _extract_changed_line_numbers(diff_txt)
        result.changed_files.append(
            ChangedFileDelta(
                file_path=path,
                change_type="modified",
                lines_added=added,
                lines_deleted=deleted,
                diff_text=diff_txt,
                before_lines=btext.splitlines()[:300],
                after_lines=htext.splitlines()[:300],
            )
        )
        before_pr = parse_scanned_file(bf)
        after_pr = parse_scanned_file(hf)
        syms, imps, apis, dbs = _compare_file_symbols(
            path, before_pr, after_pr, touched_lines, added, deleted
        )
        result.changed_symbols.extend(syms)
        result.changed_imports.extend(imps)
        result.api_changes.extend(apis)
        result.db_schema_changes.extend(dbs)

    result.summary = _build_summary(result)
    return result


def detect_changes_from_unified_diff(
    diff_text: str,
    project_symbols: List[dict],
) -> ChangeDetectionResult:
    """Parse a raw unified diff or GitHub compare patch list into file & symbol deltas."""
    result = ChangeDetectionResult()
    chunks = re.split(r"(?=^diff --git |^--- a/)", diff_text.strip(), flags=re.MULTILINE)
    if len(chunks) <= 1 and "--- " in diff_text:
        chunks = [diff_text]

    symbols_by_file: Dict[str, List[dict]] = {}
    for sym in project_symbols:
        symbols_by_file.setdefault(sym["file_path"], []).append(sym)

    for chunk in chunks:
        if not chunk.strip():
            continue
        file_m = re.search(r"^\+\+\+\s+(?:b/)?(.+)$", chunk, flags=re.MULTILINE)
        old_m = re.search(r"^---\s+(?:a/)?(.+)$", chunk, flags=re.MULTILINE)
        if not file_m and not old_m:
            continue
        new_path = normalize_rel_path(file_m.group(1).strip()) if file_m else ""
        old_path = normalize_rel_path(old_m.group(1).strip()) if old_m else ""
        if new_path == "/dev/null":
            ctype = "deleted"
            fpath = old_path
        elif old_path == "/dev/null":
            ctype = "added"
            fpath = new_path
        else:
            ctype = "modified"
            fpath = new_path or old_path

        added = sum(
            1
            for ln in chunk.splitlines()
            if ln.startswith("+") and not ln.startswith("+++")
        )
        deleted = sum(
            1
            for ln in chunk.splitlines()
            if ln.startswith("-") and not ln.startswith("---")
        )
        touched = _extract_changed_line_numbers(chunk)
        result.changed_files.append(
            ChangedFileDelta(
                file_path=fpath,
                change_type=ctype,
                lines_added=added,
                lines_deleted=deleted,
                diff_text=chunk[:12000],
            )
        )
        matched_syms = []
        for sym in symbols_by_file.get(fpath, []):
            if sym["symbol_type"] == "file":
                continue
            if any(sym["start_line"] <= ln <= sym["end_line"] for ln in touched):
                matched_syms.append(sym)
                result.changed_symbols.append(
                    ChangedSymbolDelta(
                        file_path=fpath,
                        symbol_uid=sym["symbol_uid"],
                        symbol_name=sym["qualified_name"],
                        symbol_type=sym["symbol_type"],
                        change_type=ctype,
                        lines_added=added,
                        lines_deleted=deleted,
                        before_signature=sym.get("signature"),
                        after_signature=sym.get("signature"),
                    )
                )
        if not matched_syms:
            result.changed_symbols.append(
                ChangedSymbolDelta(
                    file_path=fpath,
                    symbol_uid=make_symbol_uid(fpath, "file", fpath),
                    symbol_name=Path(fpath).name,
                    symbol_type="file",
                    change_type=ctype,
                    lines_added=added,
                    lines_deleted=deleted,
                )
            )

    result.summary = _build_summary(result)
    return result


def detect_changes_from_manual_files(
    manual_files: List[str],
    project_symbols: List[dict],
) -> ChangeDetectionResult:
    result = ChangeDetectionResult()
    normalized = {normalize_rel_path(p) for p in manual_files if p.strip()}
    for fpath in sorted(normalized):
        result.changed_files.append(
            ChangedFileDelta(
                file_path=fpath,
                change_type="modified",
                lines_added=0,
                lines_deleted=0,
                diff_text=f"Manually selected changed file: {fpath}",
            )
        )
        file_syms = [s for s in project_symbols if s["file_path"] == fpath and s["symbol_type"] != "file"]
        if file_syms:
            for sym in file_syms:
                result.changed_symbols.append(
                    ChangedSymbolDelta(
                        file_path=fpath,
                        symbol_uid=sym["symbol_uid"],
                        symbol_name=sym["qualified_name"],
                        symbol_type=sym["symbol_type"],
                        change_type="modified",
                        lines_added=0,
                        lines_deleted=0,
                        before_signature=sym.get("signature"),
                        after_signature=sym.get("signature"),
                    )
                )
        else:
            result.changed_symbols.append(
                ChangedSymbolDelta(
                    file_path=fpath,
                    symbol_uid=make_symbol_uid(fpath, "file", fpath),
                    symbol_name=Path(fpath).name,
                    symbol_type="file",
                    change_type="modified",
                    lines_added=0,
                    lines_deleted=0,
                )
            )

    result.summary = _build_summary(result)
    return result


def _build_summary(res: ChangeDetectionResult) -> Dict:
    return {
        "files_added": sum(1 for f in res.changed_files if f.change_type == "added"),
        "files_modified": sum(1 for f in res.changed_files if f.change_type == "modified"),
        "files_deleted": sum(1 for f in res.changed_files if f.change_type == "deleted"),
        "files_renamed": sum(1 for f in res.changed_files if f.change_type == "renamed"),
        "total_changed_files": len(res.changed_files),
        "total_lines_added": sum(f.lines_added for f in res.changed_files),
        "total_lines_deleted": sum(f.lines_deleted for f in res.changed_files),
        "total_changed_symbols": len(res.changed_symbols),
        "changed_imports_count": len(res.changed_imports),
        "api_changes_count": len(res.api_changes),
        "db_schema_changes_count": len(res.db_schema_changes),
        "changed_imports": res.changed_imports,
        "api_changes": res.api_changes,
        "db_schema_changes": res.db_schema_changes,
    }
