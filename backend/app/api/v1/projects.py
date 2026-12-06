from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_project
from app.core.config import get_settings
from app.core.database import get_db
from app.graph.queries import (
    bfs_traversal,
    compute_graph_metrics,
    direct_dependencies,
    load_networkx_from_db,
    reverse_dependencies,
    shortest_dependency_path,
    transitive_dependencies,
)
from app.models.code import (
    DependencyEdge,
    DetectedFramework,
    ProjectFile,
    ProjectLanguage,
    ProjectSymbol,
)
from app.models.impact import CodeChange, ImpactedComponent, RiskAssessment
from app.models.project import AnalysisJob, Project, Repository, RepositoryVersion
from app.models.testing import TestCase, TestFile, TestRecommendation
from app.models.user import AuditLog, User
from app.schemas.analysis import (
    ComponentDetailResponse,
    DependencyGraphResponse,
    GraphEdgeResponse,
    GraphNodeResponse,
)
from app.schemas.project import (
    DashboardMetricsResponse,
    FrameworkStatResponse,
    LanguageStatResponse,
    ProjectCreateRequest,
    ProjectFileResponse,
    ProjectOverviewResponse,
    ProjectResponse,
    ProjectSymbolResponse,
    ProjectVersionResponse,
)
from app.services.audit_service import record_audit_log
from app.utils.files import is_within_directory, normalize_rel_path, safe_read_text

router = APIRouter(prefix="/projects", tags=["Projects & Dependency Graph"])
settings = get_settings()


def _to_project_response(p: Project) -> ProjectResponse:
    return ProjectResponse(
        id=p.id,
        name=p.name,
        description=p.description,
        source_type=p.source_type,
        default_branch=p.default_branch,
        ignored_dirs=list(p.ignored_dirs_json or []),
        latest_version_id=p.latest_version_id,
        status=p.status,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _to_version_response(v: RepositoryVersion) -> ProjectVersionResponse:
    return ProjectVersionResponse(
        id=v.id,
        project_id=v.project_id,
        version_label=v.version_label,
        source_kind=v.source_kind,
        commit_sha=v.commit_sha,
        branch_name=v.branch_name,
        pr_number=v.pr_number,
        base_commit_sha=v.base_commit_sha,
        upload_status=v.upload_status,
        file_count=v.file_count,
        analyzed_file_count=v.analyzed_file_count,
        skipped_file_count=v.skipped_file_count,
        total_size_bytes=v.total_size_bytes,
        summary=dict(v.summary_json or {}),
        created_at=v.created_at,
    )


@router.get("/dashboard", response_model=DashboardMetricsResponse)
def get_dashboard_metrics(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    projects = (
        db.query(Project)
        .filter(Project.user_id == user.id)
        .order_by(Project.updated_at.desc())
        .all()
    )
    project_ids = [p.id for p in projects]

    if not project_ids:
        return DashboardMetricsResponse(
            total_projects=0,
            projects_analyzed=0,
            files_analyzed=0,
            dependencies_discovered=0,
            total_change_analyses=0,
            high_risk_changes=0,
            test_recommendations=0,
            risk_distribution=[
                {"category": "Low", "count": 0},
                {"category": "Medium", "count": 0},
                {"category": "High", "count": 0},
                {"category": "Critical", "count": 0},
            ],
            language_distribution=[],
            recent_projects=[],
            recent_changes=[],
            recent_activity=[],
        )

    latest_version_ids = [p.latest_version_id for p in projects if p.latest_version_id]
    files_analyzed = 0
    deps_discovered = 0
    lang_agg: Dict[str, int] = {}

    if latest_version_ids:
        files_analyzed = (
            db.query(func.count(ProjectFile.id))
            .filter(ProjectFile.version_id.in_(latest_version_ids))
            .scalar()
            or 0
        )
        deps_discovered = (
            db.query(func.count(DependencyEdge.id))
            .filter(DependencyEdge.version_id.in_(latest_version_ids))
            .scalar()
            or 0
        )
        lang_rows = (
            db.query(ProjectLanguage.language, func.sum(ProjectLanguage.file_count))
            .filter(ProjectLanguage.version_id.in_(latest_version_ids))
            .group_by(ProjectLanguage.language)
            .all()
        )
        for lang, cnt in lang_rows:
            lang_agg[lang] = int(cnt or 0)

    changes = (
        db.query(CodeChange)
        .filter(CodeChange.project_id.in_(project_ids))
        .order_by(CodeChange.created_at.desc())
        .all()
    )
    assessments = (
        db.query(RiskAssessment)
        .filter(RiskAssessment.project_id.in_(project_ids))
        .all()
    )
    risk_by_change = {a.change_id: a for a in assessments}

    risk_counts = {"low": 0, "medium": 0, "high": 0, "critical": 0}
    for a in assessments:
        cat = a.risk_category.lower()
        if cat in risk_counts:
            risk_counts[cat] += 1

    test_recs_count = (
        db.query(func.count(TestRecommendation.id))
        .filter(TestRecommendation.project_id.in_(project_ids))
        .scalar()
        or 0
    )

    proj_by_id = {p.id: p for p in projects}
    recent_changes = []
    for c in changes[:6]:
        ra = risk_by_change.get(c.id)
        recent_changes.append(
            {
                "id": c.id,
                "project_id": c.project_id,
                "project_name": proj_by_id[c.project_id].name if c.project_id in proj_by_id else "",
                "title": c.title,
                "compare_mode": c.compare_mode,
                "risk_score": ra.overall_score if ra else None,
                "risk_category": ra.risk_category if ra else None,
                "created_at": c.created_at.isoformat(),
            }
        )

    logs = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == user.id)
        .order_by(AuditLog.created_at.desc())
        .limit(8)
        .all()
    )

    return DashboardMetricsResponse(
        total_projects=len(projects),
        projects_analyzed=sum(1 for p in projects if p.status == "analyzed"),
        files_analyzed=files_analyzed,
        dependencies_discovered=deps_discovered,
        total_change_analyses=len(changes),
        high_risk_changes=risk_counts["high"] + risk_counts["critical"],
        test_recommendations=test_recs_count,
        risk_distribution=[
            {"category": "Low", "count": risk_counts["low"]},
            {"category": "Medium", "count": risk_counts["medium"]},
            {"category": "High", "count": risk_counts["high"]},
            {"category": "Critical", "count": risk_counts["critical"]},
        ],
        language_distribution=[
            {"language": k, "files": v}
            for k, v in sorted(lang_agg.items(), key=lambda kv: -kv[1])[:8]
        ],
        recent_projects=[_to_project_response(p) for p in projects[:6]],
        recent_changes=recent_changes,
        recent_activity=[
            {
                "id": lg.id,
                "action": lg.action,
                "resource_type": lg.resource_type,
                "resource_id": lg.resource_id,
                "created_at": lg.created_at.isoformat(),
            }
            for lg in logs
        ],
    )


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = Project(
        user_id=user.id,
        name=payload.name.strip(),
        description=payload.description,
        source_type=payload.source_type,
        ignored_dirs_json=payload.ignored_dirs or list(settings.DEFAULT_IGNORED_DIRS),
        status="pending",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    record_audit_log(
        db,
        user_id=user.id,
        action="project.create",
        resource_type="project",
        resource_id=project.id,
        request=request,
    )
    return _to_project_response(project)


@router.get("", response_model=List[ProjectResponse])
def list_projects(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    projects = (
        db.query(Project)
        .filter(Project.user_id == user.id)
        .order_by(Project.updated_at.desc())
        .all()
    )
    return [_to_project_response(p) for p in projects]


@router.get("/{project_id}", response_model=ProjectOverviewResponse)
def get_project_overview(
    version_id: Optional[str] = Query(default=None),
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    versions = (
        db.query(RepositoryVersion)
        .filter(RepositoryVersion.project_id == project.id)
        .order_by(RepositoryVersion.created_at.desc())
        .all()
    )
    target_version_id = version_id or project.latest_version_id or (versions[0].id if versions else None)
    latest_version = next((v for v in versions if v.id == target_version_id), None)

    repo = db.query(Repository).filter(Repository.project_id == project.id).first()
    repo_info = None
    if repo:
        repo_info = {
            "id": repo.id,
            "provider": repo.provider,
            "url": repo.url,
            "owner": repo.owner,
            "repo_name": repo.repo_name,
            "is_private": repo.is_private,
            "default_branch": repo.default_branch,
            "metadata": repo.metadata_json,
        }

    languages: List[LanguageStatResponse] = []
    frameworks: List[FrameworkStatResponse] = []
    api_endpoints: List[ProjectSymbolResponse] = []
    db_models: List[ProjectSymbolResponse] = []
    test_summary: Dict[str, Any] = {"test_files": [], "total_test_cases": 0}
    inventory: Dict[str, Any] = {}
    directory_tree: List[Dict[str, Any]] = []
    warnings: List[str] = []

    if latest_version:
        lang_rows = (
            db.query(ProjectLanguage)
            .filter(ProjectLanguage.version_id == latest_version.id)
            .all()
        )
        languages = [
            LanguageStatResponse(
                language=l.language,
                file_count=l.file_count,
                line_count=l.line_count,
                percentage=l.percentage,
                parser_support=l.parser_support,
            )
            for l in lang_rows
        ]
        fw_rows = (
            db.query(DetectedFramework)
            .filter(DetectedFramework.version_id == latest_version.id)
            .all()
        )
        frameworks = [
            FrameworkStatResponse(
                name=f.name,
                category=f.category,
                language=f.language,
                confidence=f.confidence,
                evidence_file=f.evidence_file,
            )
            for f in fw_rows
        ]
        ep_rows = (
            db.query(ProjectSymbol)
            .filter(
                ProjectSymbol.version_id == latest_version.id,
                ProjectSymbol.symbol_type == "api_endpoint",
            )
            .all()
        )
        api_endpoints = [
            ProjectSymbolResponse(
                id=s.id,
                symbol_uid=s.symbol_uid,
                name=s.name,
                qualified_name=s.qualified_name,
                symbol_type=s.symbol_type,
                file_path=s.file_path,
                signature=s.signature,
                start_line=s.start_line,
                end_line=s.end_line,
                metadata=s.metadata_json,
            )
            for s in ep_rows
        ]
        model_rows = (
            db.query(ProjectSymbol)
            .filter(
                ProjectSymbol.version_id == latest_version.id,
                ProjectSymbol.symbol_type == "db_model",
            )
            .all()
        )
        db_models = [
            ProjectSymbolResponse(
                id=s.id,
                symbol_uid=s.symbol_uid,
                name=s.name,
                qualified_name=s.qualified_name,
                symbol_type=s.symbol_type,
                file_path=s.file_path,
                signature=s.signature,
                start_line=s.start_line,
                end_line=s.end_line,
                metadata=s.metadata_json,
            )
            for s in model_rows
        ]
        tf_rows = db.query(TestFile).filter(TestFile.version_id == latest_version.id).all()
        tc_count = db.query(func.count(TestCase.id)).filter(TestCase.version_id == latest_version.id).scalar() or 0
        test_summary = {
            "total_test_files": len(tf_rows),
            "total_test_cases": tc_count,
            "frameworks": sorted({t.framework for t in tf_rows}),
            "test_files": [
                {"file_path": t.file_path, "framework": t.framework, "test_count": t.test_count}
                for t in tf_rows
            ],
        }
        summary = dict(latest_version.summary_json or {})
        inventory = {k: v for k, v in summary.items() if k not in ("directory_tree", "warnings")}
        directory_tree = summary.get("directory_tree", [])
        warnings = summary.get("warnings", [])

    return ProjectOverviewResponse(
        project=_to_project_response(project),
        repository=repo_info,
        latest_version=_to_version_response(latest_version) if latest_version else None,
        versions=[_to_version_response(v) for v in versions],
        languages=languages,
        frameworks=frameworks,
        inventory=inventory,
        directory_tree=directory_tree,
        api_endpoints=api_endpoints,
        db_models=db_models,
        test_summary=test_summary,
        warnings=warnings,
    )


@router.delete("/{project_id}", status_code=status.HTTP_200_OK)
def delete_project(
    request: Request,
    project: Project = Depends(get_owned_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pid = project.id
    db.delete(project)
    db.commit()
    record_audit_log(
        db,
        user_id=user.id,
        action="project.delete",
        resource_type="project",
        resource_id=pid,
        request=request,
    )
    return {"message": "Project and associated analysis data deleted."}


@router.get("/{project_id}/files", response_model=List[ProjectFileResponse])
def list_project_files(
    version_id: Optional[str] = Query(default=None),
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    vid = version_id or project.latest_version_id
    if not vid:
        return []
    rows = (
        db.query(ProjectFile)
        .filter(ProjectFile.version_id == vid)
        .order_by(ProjectFile.file_path.asc())
        .all()
    )
    return [
        ProjectFileResponse(
            id=f.id,
            file_path=f.file_path,
            language=f.language,
            size_bytes=f.size_bytes,
            line_count=f.line_count,
            is_test=f.is_test,
            is_config=f.is_config,
            is_entry_point=f.is_entry_point,
            parse_status=f.parse_status,
            parse_error=f.parse_error,
        )
        for f in rows
    ]


@router.get("/{project_id}/files/content")
def get_project_file_content(
    file_path: str = Query(..., min_length=1),
    version_id: Optional[str] = Query(default=None),
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    vid = version_id or project.latest_version_id
    if not vid:
        raise HTTPException(status_code=404, detail="No analyzed version available.")
    ver = db.query(RepositoryVersion).filter(RepositoryVersion.id == vid, RepositoryVersion.project_id == project.id).first()
    if not ver or not ver.storage_path:
        raise HTTPException(status_code=404, detail="Snapshot workspace unavailable.")
    root = Path(ver.storage_path).resolve()
    rel = normalize_rel_path(file_path)
    target = (root / rel).resolve()
    if not is_within_directory(root, target) or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found in project snapshot.")
    text = safe_read_text(target, max_bytes=300_000)
    if text is None:
        raise HTTPException(status_code=400, detail="File is binary or too large to preview.")
    return {"file_path": rel, "content": text}


@router.get("/{project_id}/graph", response_model=DependencyGraphResponse)
def get_project_dependency_graph(
    version_id: Optional[str] = Query(default=None),
    node_type: Optional[str] = Query(default=None),
    language: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    focus_uid: Optional[str] = Query(default=None),
    direction: str = Query(default="both", pattern="^(both|incoming|outgoing)$"),
    depth: int = Query(default=2, ge=1, le=5),
    max_nodes: int = Query(default=160, ge=10, le=500),
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    vid = version_id or project.latest_version_id
    if not vid:
        raise HTTPException(status_code=404, detail="No analyzed version found for this project.")

    symbols = db.query(ProjectSymbol).filter(ProjectSymbol.version_id == vid).all()
    edges = db.query(DependencyEdge).filter(DependencyEdge.version_id == vid).all()
    files = db.query(ProjectFile).filter(ProjectFile.version_id == vid).all()
    file_lang = {f.file_path: f.language for f in files}

    g, by_id, by_uid = load_networkx_from_db(symbols, edges)
    metrics = compute_graph_metrics(g)
    deg_cent = metrics.get("degree_centrality", {})

    # Determine candidate UIDs
    selected_uids: set[str]
    if focus_uid and focus_uid in g:
        trav = bfs_traversal(g, focus_uid, direction=direction, max_depth=depth)
        selected_uids = {focus_uid} | {item["symbol_uid"] for item in trav}
    else:
        selected_uids = set(g.nodes)

    filtered_uids: List[str] = []
    search_lower = (search or "").strip().lower()
    for uid in selected_uids:
        sym = by_uid.get(uid)
        if not sym:
            continue
        lang = file_lang.get(sym.file_path, "Unknown")
        if node_type and sym.symbol_type != node_type:
            continue
        if language and lang.lower() != language.lower():
            continue
        if search_lower and (
            search_lower not in sym.name.lower()
            and search_lower not in sym.qualified_name.lower()
            and search_lower not in sym.file_path.lower()
        ):
            continue
        filtered_uids.append(uid)

    # Sort by centrality + file nodes first so truncated graphs remain coherent
    filtered_uids.sort(
        key=lambda u: (
            -deg_cent.get(u, 0.0),
            0 if by_uid[u].symbol_type in ("file", "api_endpoint", "db_model", "class") else 1,
            by_uid[u].file_path,
        )
    )

    truncated = len(filtered_uids) > max_nodes
    kept_uids = set(filtered_uids[:max_nodes])

    node_responses = [
        GraphNodeResponse(
            id=by_uid[u].id,
            symbol_uid=u,
            label=by_uid[u].name,
            qualified_name=by_uid[u].qualified_name,
            node_type=by_uid[u].symbol_type,
            file_path=by_uid[u].file_path,
            language=file_lang.get(by_uid[u].file_path, "Unknown"),
            start_line=by_uid[u].start_line,
            end_line=by_uid[u].end_line,
            signature=by_uid[u].signature,
            in_degree=g.in_degree(u),
            out_degree=g.out_degree(u),
            centrality=round(deg_cent.get(u, 0.0), 4),
            metadata=by_uid[u].metadata_json,
        )
        for u in sorted(kept_uids)
    ]

    edge_responses = []
    for e in edges:
        src = by_id.get(e.source_symbol_id)
        tgt = by_id.get(e.target_symbol_id)
        if src and tgt and src.symbol_uid in kept_uids and tgt.symbol_uid in kept_uids:
            edge_responses.append(
                GraphEdgeResponse(
                    id=e.id,
                    source=src.symbol_uid,
                    target=tgt.symbol_uid,
                    edge_type=e.edge_type,
                    confidence=e.confidence,
                    evidence=e.evidence,
                    source_file=e.source_file,
                    source_line=e.source_line,
                )
            )

    return DependencyGraphResponse(
        project_id=project.id,
        version_id=vid,
        total_nodes=len(symbols),
        total_edges=len(edges),
        truncated=truncated,
        nodes=node_responses,
        edges=edge_responses,
        metrics={
            "node_count": metrics["node_count"],
            "edge_count": metrics["edge_count"],
            "connected_components": metrics["connected_components"],
            "top_central_nodes": metrics["top_central_nodes"],
        },
    )


@router.get("/{project_id}/dependencies")
def query_project_dependencies(
    source_uid: Optional[str] = Query(default=None),
    target_uid: Optional[str] = Query(default=None),
    version_id: Optional[str] = Query(default=None),
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    vid = version_id or project.latest_version_id
    if not vid:
        raise HTTPException(status_code=404, detail="No analyzed version available.")
    symbols = db.query(ProjectSymbol).filter(ProjectSymbol.version_id == vid).all()
    edges = db.query(DependencyEdge).filter(DependencyEdge.version_id == vid).all()
    g, _by_id, _by_uid = load_networkx_from_db(symbols, edges)

    if source_uid and target_uid:
        path = shortest_dependency_path(g, source_uid, target_uid)
        return {"source_uid": source_uid, "target_uid": target_uid, "shortest_path": path}
    if source_uid:
        return {
            "source_uid": source_uid,
            "direct": direct_dependencies(g, source_uid),
            "transitive_outgoing": transitive_dependencies(g, source_uid, max_depth=4),
            "transitive_incoming": reverse_dependencies(g, source_uid, max_depth=4),
        }
    return compute_graph_metrics(g)


@router.get("/{project_id}/components/{component_id}", response_model=ComponentDetailResponse)
def get_component_detail(
    component_id: str,
    version_id: Optional[str] = Query(default=None),
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    vid = version_id or project.latest_version_id
    if not vid:
        raise HTTPException(status_code=404, detail="No analyzed version available.")
    symbols = db.query(ProjectSymbol).filter(ProjectSymbol.version_id == vid).all()
    edges = db.query(DependencyEdge).filter(DependencyEdge.version_id == vid).all()
    files = db.query(ProjectFile).filter(ProjectFile.version_id == vid).all()
    file_lang = {f.file_path: f.language for f in files}

    g, by_id, by_uid = load_networkx_from_db(symbols, edges)
    target = by_id.get(component_id) or by_uid.get(component_id)
    if not target:
        raise HTTPException(status_code=404, detail="Component symbol not found.")

    metrics = compute_graph_metrics(g)
    deg_cent = metrics.get("degree_centrality", {})
    uid = target.symbol_uid
    direct = direct_dependencies(g, uid)

    def enrich(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out = []
        for it in items:
            s = by_uid.get(it["symbol_uid"])
            if s:
                out.append(
                    {
                        "id": s.id,
                        "symbol_uid": s.symbol_uid,
                        "name": s.name,
                        "qualified_name": s.qualified_name,
                        "symbol_type": s.symbol_type,
                        "file_path": s.file_path,
                        "edge_type": it.get("edge_type"),
                        "confidence": it.get("confidence"),
                        "evidence": it.get("evidence"),
                        "source_line": it.get("source_line"),
                    }
                )
        return out

    trans_out = transitive_dependencies(g, uid, max_depth=4)
    trans_in = reverse_dependencies(g, uid, max_depth=4)

    return ComponentDetailResponse(
        node=GraphNodeResponse(
            id=target.id,
            symbol_uid=target.symbol_uid,
            label=target.name,
            qualified_name=target.qualified_name,
            node_type=target.symbol_type,
            file_path=target.file_path,
            language=file_lang.get(target.file_path, "Unknown"),
            start_line=target.start_line,
            end_line=target.end_line,
            signature=target.signature,
            in_degree=g.in_degree(uid) if uid in g else 0,
            out_degree=g.out_degree(uid) if uid in g else 0,
            centrality=round(deg_cent.get(uid, 0.0), 4),
            metadata=target.metadata_json,
        ),
        incoming_dependencies=enrich(direct["incoming"]),
        outgoing_dependencies=enrich(direct["outgoing"]),
        transitive_dependents_count=len(trans_in),
        transitive_dependencies_count=len(trans_out),
    )
