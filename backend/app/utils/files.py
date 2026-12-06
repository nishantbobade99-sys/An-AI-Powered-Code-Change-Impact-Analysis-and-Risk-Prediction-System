from __future__ import annotations

import hashlib
import os
import shutil
import time
from pathlib import Path
from typing import Dict, Iterable, List, Set

from app.core.config import get_settings

settings = get_settings()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_rel_path(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def should_ignore_path(rel_path: str, ignored_dirs: Set[str]) -> bool:
    parts = [p for p in normalize_rel_path(rel_path).split("/") if p]
    return any(part in ignored_dirs for part in parts[:-1]) or (
        len(parts) > 0 and parts[0] in ignored_dirs
    )


def build_directory_tree(file_paths: Iterable[str], max_nodes: int = 400) -> List[Dict]:
    """Build a nested directory tree structure from relative file paths."""
    root: Dict[str, dict] = {}
    count = 0
    for rel in sorted(file_paths):
        if count >= max_nodes:
            break
        parts = [p for p in normalize_rel_path(rel).split("/") if p]
        cursor = root
        for idx, part in enumerate(parts):
            is_file = idx == len(parts) - 1
            if part not in cursor:
                cursor[part] = {
                    "name": part,
                    "path": "/".join(parts[: idx + 1]),
                    "type": "file" if is_file else "directory",
                    "children": {} if not is_file else None,
                }
                count += 1
            if not is_file:
                cursor = cursor[part]["children"]

    def _to_list(node_map: Dict[str, dict]) -> List[Dict]:
        items = []
        for key in sorted(
            node_map.keys(),
            key=lambda k: (0 if node_map[k]["type"] == "directory" else 1, k.lower()),
        ):
            item = dict(node_map[key])
            if item["children"] is not None:
                item["children"] = _to_list(item["children"])
            else:
                item.pop("children", None)
            items.append(item)
        return items

    return _to_list(root)


def cleanup_expired_workspaces(retention_hours: int | None = None) -> int:
    """Remove temporary snapshot workspaces older than retention policy."""
    hours = retention_hours if retention_hours is not None else settings.TEMP_RETENTION_HOURS
    if hours <= 0:
        return 0
    cutoff = time.time() - (hours * 3600)
    removed = 0
    tmp_root = settings.storage_path / "tmp"
    if not tmp_root.exists():
        return 0
    for entry in tmp_root.iterdir():
        try:
            if entry.stat().st_mtime < cutoff:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
                removed += 1
        except OSError:
            continue
    return removed


def safe_read_text(path: Path, max_bytes: int = 1_500_000) -> str | None:
    try:
        if path.stat().st_size > max_bytes:
            return None
        raw = path.read_bytes()
        if b"\x00" in raw[:4096]:
            return None
        return raw.decode("utf-8", errors="replace")
    except OSError:
        return None


def is_within_directory(base: Path, target: Path) -> bool:
    try:
        base_res = base.resolve()
        target_res = target.resolve()
        return os.path.commonpath([str(base_res), str(target_res)]) == str(base_res)
    except Exception:
        return False
