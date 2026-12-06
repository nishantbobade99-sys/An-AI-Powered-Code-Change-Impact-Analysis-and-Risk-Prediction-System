from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx

from app.models.code import DependencyEdge, ProjectSymbol


def load_networkx_from_db(
    symbols: List[ProjectSymbol],
    edges: List[DependencyEdge],
) -> Tuple[nx.DiGraph, Dict[str, ProjectSymbol], Dict[str, ProjectSymbol]]:
    """Reconstruct a NetworkX DiGraph from persisted ProjectSymbol and DependencyEdge rows."""
    g = nx.DiGraph()
    by_id: Dict[str, ProjectSymbol] = {}
    by_uid: Dict[str, ProjectSymbol] = {}

    for s in symbols:
        by_id[s.id] = s
        by_uid[s.symbol_uid] = s
        g.add_node(
            s.symbol_uid,
            id=s.id,
            name=s.name,
            qualified_name=s.qualified_name,
            symbol_type=s.symbol_type,
            file_path=s.file_path,
            start_line=s.start_line,
            end_line=s.end_line,
            signature=s.signature,
        )

    for e in edges:
        src = by_id.get(e.source_symbol_id)
        tgt = by_id.get(e.target_symbol_id)
        if not src or not tgt:
            continue
        if not g.has_edge(src.symbol_uid, tgt.symbol_uid):
            g.add_edge(
                src.symbol_uid,
                tgt.symbol_uid,
                id=e.id,
                edge_type=e.edge_type,
                edge_types=[e.edge_type],
                confidence=e.confidence,
                evidence=e.evidence or "",
                source_file=e.source_file,
                source_line=e.source_line,
            )
        else:
            data = g[src.symbol_uid][tgt.symbol_uid]
            if e.edge_type not in data["edge_types"]:
                data["edge_types"].append(e.edge_type)

    return g, by_id, by_uid


def bfs_traversal(g: nx.DiGraph, start_uid: str, direction: str = "outgoing", max_depth: int = 4) -> List[Dict[str, Any]]:
    if start_uid not in g:
        return []
    visited: Set[str] = {start_uid}
    queue = deque([(start_uid, 0, [start_uid])])
    results: List[Dict[str, Any]] = []

    while queue:
        node, depth, path = queue.popleft()
        if depth >= max_depth:
            continue
        neighbors = (
            list(g.successors(node))
            if direction == "outgoing"
            else (
                list(g.predecessors(node))
                if direction == "incoming"
                else list(set(g.successors(node)) | set(g.predecessors(node)))
            )
        )
        for nxt in neighbors:
            if nxt in visited:
                continue
            visited.add(nxt)
            new_path = path + [nxt]
            edge_data = g.get_edge_data(node, nxt) or g.get_edge_data(nxt, node) or {}
            results.append(
                {
                    "symbol_uid": nxt,
                    "distance": depth + 1,
                    "path": new_path,
                    "edge_type": edge_data.get("edge_type", "DEPENDS_ON"),
                    "confidence": edge_data.get("confidence", "confirmed"),
                    "evidence": edge_data.get("evidence", ""),
                }
            )
            queue.append((nxt, depth + 1, new_path))
    return results


def dfs_traversal(g: nx.DiGraph, start_uid: str, direction: str = "outgoing", max_depth: int = 4) -> List[str]:
    if start_uid not in g:
        return []
    visited: Set[str] = set()
    order: List[str] = []

    def _dfs(curr: str, depth: int) -> None:
        if curr in visited or depth > max_depth:
            return
        visited.add(curr)
        if curr != start_uid:
            order.append(curr)
        neighbors = g.successors(curr) if direction == "outgoing" else g.predecessors(curr)
        for nxt in neighbors:
            _dfs(nxt, depth + 1)

    _dfs(start_uid, 0)
    return order


def direct_dependencies(g: nx.DiGraph, node_uid: str) -> Dict[str, List[Dict[str, Any]]]:
    if node_uid not in g:
        return {"incoming": [], "outgoing": []}
    outgoing = []
    for tgt in g.successors(node_uid):
        edata = g.get_edge_data(node_uid, tgt) or {}
        outgoing.append({"symbol_uid": tgt, **edata})
    incoming = []
    for src in g.predecessors(node_uid):
        edata = g.get_edge_data(src, node_uid) or {}
        incoming.append({"symbol_uid": src, **edata})
    return {"incoming": incoming, "outgoing": outgoing}


def transitive_dependencies(g: nx.DiGraph, node_uid: str, max_depth: int = 5) -> List[Dict[str, Any]]:
    return bfs_traversal(g, node_uid, direction="outgoing", max_depth=max_depth)


def reverse_dependencies(g: nx.DiGraph, node_uid: str, max_depth: int = 5) -> List[Dict[str, Any]]:
    return bfs_traversal(g, node_uid, direction="incoming", max_depth=max_depth)


def shortest_dependency_path(g: nx.DiGraph, source_uid: str, target_uid: str) -> Optional[List[str]]:
    if source_uid not in g or target_uid not in g:
        return None
    try:
        return nx.shortest_path(g, source=source_uid, target=target_uid)
    except nx.NetworkXNoPath:
        try:
            return nx.shortest_path(g.to_undirected(), source=source_uid, target=target_uid)
        except nx.NetworkXNoPath:
            return None


def compute_graph_metrics(g: nx.DiGraph) -> Dict[str, Any]:
    num_nodes = g.number_of_nodes()
    num_edges = g.number_of_edges()
    if num_nodes == 0:
        return {
            "node_count": 0,
            "edge_count": 0,
            "connected_components": 0,
            "degree_centrality": {},
            "betweenness_centrality": {},
            "top_central_nodes": [],
        }

    deg_cent = nx.degree_centrality(g)
    if num_nodes <= 300:
        betw_cent = nx.betweenness_centrality(g, normalized=True)
    else:
        betw_cent = nx.betweenness_centrality(g, k=min(80, num_nodes), normalized=True, seed=42)

    weak_components = nx.number_weakly_connected_components(g)
    top_nodes = sorted(
        (
            {
                "symbol_uid": uid,
                "name": g.nodes[uid].get("name", uid),
                "file_path": g.nodes[uid].get("file_path", ""),
                "symbol_type": g.nodes[uid].get("symbol_type", ""),
                "degree_centrality": round(deg_cent.get(uid, 0.0), 4),
                "betweenness_centrality": round(betw_cent.get(uid, 0.0), 4),
                "in_degree": g.in_degree(uid),
                "out_degree": g.out_degree(uid),
            }
            for uid in g.nodes
        ),
        key=lambda item: (-item["degree_centrality"], -item["in_degree"]),
    )[:10]

    return {
        "node_count": num_nodes,
        "edge_count": num_edges,
        "connected_components": weak_components,
        "degree_centrality": deg_cent,
        "betweenness_centrality": betw_cent,
        "top_central_nodes": top_nodes,
    }
