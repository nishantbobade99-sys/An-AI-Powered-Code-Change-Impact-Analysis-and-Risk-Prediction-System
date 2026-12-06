from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Dict, List, Set, Tuple

import networkx as nx

from app.impact.change_detector import ChangedSymbolDelta
from app.models.code import ProjectSymbol


@dataclass
class ImpactedItem:
    symbol_id: str | None
    symbol_uid: str
    component_name: str
    file_path: str
    component_type: str
    impact_level: str  # direct | indirect
    impact_category: str
    distance: int
    direction: str  # upstream_caller | downstream_callee | bidirectional
    relationship_type: str
    dependency_path: List[str]
    criticality: str  # low | medium | high | critical
    confidence: str
    evidence: str
    explanation: str


def _classify_category(
    target_sym: ProjectSymbol,
    edge_type: str,
    distance: int,
    changed_files: Set[str],
) -> str:
    if target_sym.symbol_type == "test_case" or edge_type == "TESTS":
        return "test_impact"
    if target_sym.symbol_type == "api_endpoint" or edge_type == "EXPOSES_API":
        return "api_impact"
    if target_sym.symbol_type == "db_model" or edge_type == "ACCESSES_MODEL":
        return "database_impact"
    src_top = next(iter(changed_files), "").split("/")[0] if changed_files else ""
    tgt_top = target_sym.file_path.split("/")[0]
    if src_top and tgt_top and src_top != tgt_top and distance >= 1:
        return "cross_module_impact"
    if distance == 1:
        return "direct_impact"
    return "indirect_impact"


def _compute_criticality(sym: ProjectSymbol, in_degree: int, out_degree: int) -> str:
    if sym.symbol_type in ("api_endpoint", "db_model"):
        return "high" if in_degree < 4 else "critical"
    if in_degree >= 6 or (in_degree + out_degree) >= 10:
        return "critical"
    if in_degree >= 3:
        return "high"
    if in_degree >= 1:
        return "medium"
    return "low"


def _build_explanation(
    sym: ProjectSymbol,
    direction: str,
    edge_type: str,
    distance: int,
    path: List[str],
    evidence: str,
) -> str:
    rel_desc = "direct" if distance == 1 else f"indirect (distance {distance})"
    dir_phrase = (
        "depends on / calls into the changed code"
        if direction == "upstream_caller"
        else "is called or used by the changed code"
    )
    path_preview = " -> ".join(PurePosixPath(p.split("::")[0]).name + ":" + p.split("::")[-1] for p in path)
    return (
        f"Potentially affected ({rel_desc} {edge_type} relationship). "
        f"{sym.qualified_name} ({sym.symbol_type}) {dir_phrase}. "
        f"Requires validation for possible regression along path [{path_preview}]. "
        f"Evidence: {evidence or 'static graph edge'}."
    )


def analyze_impact(
    g: nx.DiGraph,
    symbols_by_uid: Dict[str, ProjectSymbol],
    changed_symbols: List[ChangedSymbolDelta],
    changed_files: List[str],
    max_depth: int = 4,
) -> List[ImpactedItem]:
    """
    Traverse the dependency graph directionally from changed symbols and changed files:
    - Upstream traversal (incoming edges / predecessors): components that import, call, inherit,
      expose, or test the changed component. Primary source of regression impact.
    - Downstream traversal (outgoing edges / successors, depth 1-2): dependencies touched by
      the modified code (e.g., DB models or downstream services) that require contract validation.
    """
    seed_uids: Set[str] = set()
    changed_file_set = set(changed_files)

    for cs in changed_symbols:
        if cs.symbol_uid in g:
            seed_uids.add(cs.symbol_uid)
    for fpath in changed_file_set:
        file_uid = f"{fpath}::file::{fpath}"
        if file_uid in g:
            seed_uids.add(file_uid)
        # Also seed any symbol in that file if exact symbol wasn't matched (e.g. newly added/deleted)
        for uid, sym in symbols_by_uid.items():
            if sym.file_path == fpath and uid in g and cs_match(sym, changed_symbols):
                seed_uids.add(uid)

    if not seed_uids:
        return []

    best_hits: Dict[Tuple[str, str], ImpactedItem] = {}

    def traverse(direction: str, depth_limit: int) -> None:
        visited: Dict[str, int] = {uid: 0 for uid in seed_uids}
        queue = deque([(uid, 0, [uid]) for uid in sorted(seed_uids)])

        while queue:
            curr, dist, path = queue.popleft()
            if dist >= depth_limit:
                continue

            neighbors = list(g.predecessors(curr)) if direction == "upstream_caller" else list(g.successors(curr))
            for nxt in neighbors:
                if nxt in seed_uids:
                    continue
                new_dist = dist + 1
                if nxt in visited and visited[nxt] <= new_dist:
                    continue
                visited[nxt] = new_dist
                new_path = path + [nxt]

                edge_data = (
                    g.get_edge_data(nxt, curr)
                    if direction == "upstream_caller"
                    else g.get_edge_data(curr, nxt)
                ) or {}
                edge_type = edge_data.get("edge_type", "DEPENDS_ON")
                confidence = edge_data.get("confidence", "confirmed")
                evidence = edge_data.get("evidence", "")

                sym = symbols_by_uid.get(nxt)
                if not sym:
                    continue

                # Avoid flooding with self-file symbols unless it's an API endpoint, DB model, or test case
                if sym.file_path in changed_file_set and sym.symbol_type not in (
                    "api_endpoint",
                    "db_model",
                    "test_case",
                ):
                    queue.append((nxt, new_dist, new_path))
                    continue

                in_deg = g.in_degree(nxt)
                out_deg = g.out_degree(nxt)
                item = ImpactedItem(
                    symbol_id=sym.id,
                    symbol_uid=sym.symbol_uid,
                    component_name=sym.qualified_name,
                    file_path=sym.file_path,
                    component_type=sym.symbol_type,
                    impact_level="direct" if new_dist == 1 else "indirect",
                    impact_category=_classify_category(sym, edge_type, new_dist, changed_file_set),
                    distance=new_dist,
                    direction=direction,
                    relationship_type=edge_type,
                    dependency_path=new_path,
                    criticality=_compute_criticality(sym, in_deg, out_deg),
                    confidence=confidence,
                    evidence=evidence or f"{edge_type} at distance {new_dist}",
                    explanation=_build_explanation(sym, direction, edge_type, new_dist, new_path, evidence),
                )

                key = (sym.symbol_uid, direction)
                if key not in best_hits or item.distance < best_hits[key].distance:
                    best_hits[key] = item

                queue.append((nxt, new_dist, new_path))

    traverse("upstream_caller", max_depth)
    traverse("downstream_callee", min(2, max_depth))

    # Merge same symbol_uid if hit from both directions
    merged: Dict[str, ImpactedItem] = {}
    for (uid, _dir), item in best_hits.items():
        if uid not in merged:
            merged[uid] = item
        else:
            existing = merged[uid]
            existing.direction = "bidirectional"
            if item.distance < existing.distance:
                existing.distance = item.distance
                existing.impact_level = item.impact_level

    return sorted(
        merged.values(),
        key=lambda x: (
            0 if x.impact_level == "direct" else 1,
            x.distance,
            0 if x.criticality == "critical" else (1 if x.criticality == "high" else 2),
            x.file_path,
        ),
    )


def cs_match(sym: ProjectSymbol, changed_symbols: List[ChangedSymbolDelta]) -> bool:
    for cs in changed_symbols:
        if cs.symbol_uid == sym.symbol_uid or cs.symbol_name == sym.qualified_name:
            return True
    return False
