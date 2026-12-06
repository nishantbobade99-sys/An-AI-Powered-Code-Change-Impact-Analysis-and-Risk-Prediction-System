from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.ai.assistant import suggest_ai_test_scenarios
from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decrypt_secret
from app.graph.queries import load_networkx_from_db
from app.impact.change_detector import (
    ChangeDetectionResult,
    ChangedFileDelta,
    detect_changes_between_directories,
    detect_changes_from_manual_files,
    detect_changes_from_unified_diff,
)
from app.impact.impact_analyzer import analyze_impact
from app.models.ai_report import AnalysisReport
from app.models.code import DependencyEdge, ProjectSymbol
from app.models.impact import (
    ChangedSymbol,
    CodeChange,
    ImpactedComponent,
    RiskAssessment,
    RiskFactor,
)
from app.models.project import Project, Repository, RepositoryVersion
from app.models.testing import TestCase, TestFile, TestRecommendation
from app.models.user import User
from app.risk.risk_engine import calculate_risk_assessment
from app.schemas.change import (
    ChangeAnalysisDetailResponse,
    ChangedSymbolResponse,
    CompareRequest,
    ImpactedComponentResponse,
    RiskAssessmentResponse,
    RiskFactorResponse,
    TestRecommendationResponse,
)
from app.services.audit_service import record_audit_log
from app.services.github_service import GitHubIntegrationError, GitHubService
from app.testing.test_engine import recommend_tests_for_change

router = APIRouter(prefix="/changes", tags=["Change Detection & Impact Analysis"])
settings = get_settings()


def _serialize_change_detail(change: CodeChange, db: Session, coverage_gaps: Optional[List[Dict]] = None) -> ChangeAnalysisDetailResponse:
    changed_syms = (
        db.query(ChangedSymbol).filter(ChangedSymbol.change_id == change.id).all()
    )
    impacted = (
        db.query(ImpactedComponent).filter(ImpactedComponent.change_id == change.id).all()
    )
    ra = (
        db.query(RiskAssessment).filter(RiskAssessment.change_id == change.id).first()
    )
    factors = (
        db.query(RiskFactor).filter(RiskFactor.assessment_id == ra.id).all()
        if ra
        else []
    )
    test_recs = (
        db.query(TestRecommendation)
        .filter(TestRecommendation.change_id == change.id)
        .order_by(TestRecommendation.rank_score.desc())
        .all()
    )

    ra_resp = None
    if ra:
        ra_resp = RiskAssessmentResponse(
            id=ra.id,
            overall_score=ra.overall_score,
            risk_category=ra.risk_category,
            thresholds=ra.thresholds_json,
            weights=ra.weights_json,
            summary=ra.summary,
            recommended_actions=ra.recommended_actions_json,
            model_type=ra.model_type,
            facts_vs_heuristics=ra.facts_vs_heuristics_json,
            factors=[
                RiskFactorResponse(
                    factor_key=f.factor_key,
                    factor_name=f.factor_name,
                    raw_value=f.raw_value,
                    normalized_score=f.normalized_score,
                    weight=f.weight,
                    weighted_contribution=f.weighted_contribution,
                    basis=f.basis,
                    explanation=f.explanation,
                )
                for f in factors
            ],
        )

    return ChangeAnalysisDetailResponse(
        id=change.id,
        project_id=change.project_id,
        compare_mode=change.compare_mode,
        title=change.title,
        base_ref=change.base_ref,
        head_ref=change.head_ref,
        base_version_id=change.base_version_id,
        head_version_id=change.head_version_id,
        summary=change.summary_json,
        changed_files=change.changed_files_json,
        changed_symbols=[
            ChangedSymbolResponse(
                id=s.id,
                file_path=s.file_path,
                symbol_uid=s.symbol_uid,
                symbol_name=s.symbol_name,
                symbol_type=s.symbol_type,
                change_type=s.change_type,
                lines_added=s.lines_added,
                lines_deleted=s.lines_deleted,
                before_signature=s.before_signature,
                after_signature=s.after_signature,
            )
            for s in changed_syms
        ],
        impacted_components=[
            ImpactedComponentResponse(
                id=i.id,
                symbol_uid=i.symbol_uid,
                component_name=i.component_name,
                file_path=i.file_path,
                component_type=i.component_type,
                impact_level=i.impact_level,
                impact_category=i.impact_category,
                distance=i.distance,
                direction=i.direction,
                relationship_type=i.relationship_type,
                dependency_path=i.dependency_path_json,
                criticality=i.criticality,
                confidence=i.confidence,
                evidence=i.evidence,
                explanation=i.explanation,
            )
            for i in impacted
        ],
        risk_assessment=ra_resp,
        test_recommendations=[
            TestRecommendationResponse(
                id=t.id,
                test_file_path=t.test_file_path,
                test_name=t.test_name,
                framework=t.framework,
                priority=t.priority,
                rank_score=t.rank_score,
                mapping_type=t.mapping_type,
                reason=t.reason,
                related_components=t.related_components_json,
                expected_purpose=t.expected_purpose,
                is_ai_suggested=t.is_ai_suggested,
                suggested_scenario=t.suggested_scenario_json,
            )
            for t in test_recs
        ],
        coverage_gaps=coverage_gaps if coverage_gaps is not None else change.summary_json.get("coverage_gaps", []),
        created_at=change.created_at,
    )


def _get_owned_change(change_id: str, user: User, db: Session) -> tuple[CodeChange, Project]:
    change = db.query(CodeChange).filter(CodeChange.id == change_id).first()
    if not change:
        raise HTTPException(status_code=404, detail="Change analysis not found.")
    project = (
        db.query(Project)
        .filter(Project.id == change.project_id, Project.user_id == user.id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=404, detail="Change analysis access denied.")
    return change, project


@router.post("/compare", response_model=ChangeAnalysisDetailResponse, status_code=status.HTTP_201_CREATED)
def compare_and_analyze_impact(
    payload: CompareRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = (
        db.query(Project)
        .filter(Project.id == payload.project_id, Project.user_id == user.id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    graph_version_id = payload.base_version_id or project.latest_version_id
    if not graph_version_id:
        raise HTTPException(status_code=400, detail="Project must be analyzed before running impact comparison.")

    symbols = db.query(ProjectSymbol).filter(ProjectSymbol.version_id == graph_version_id).all()
    edges = db.query(DependencyEdge).filter(DependencyEdge.version_id == graph_version_id).all()
    test_files = db.query(TestFile).filter(TestFile.version_id == graph_version_id).all()
    test_cases = db.query(TestCase).filter(TestCase.version_id == graph_version_id).all()

    symbol_dicts = [
        {
            "symbol_uid": s.symbol_uid,
            "qualified_name": s.qualified_name,
            "symbol_type": s.symbol_type,
            "file_path": s.file_path,
            "start_line": s.start_line,
            "end_line": s.end_line,
            "signature": s.signature,
        }
        for s in symbols
    ]

    detection: ChangeDetectionResult
    base_ref = payload.base_ref
    head_ref = payload.head_ref
    default_title = payload.title

    if payload.compare_mode == "zip_snapshots":
        if not payload.base_version_id or not payload.head_version_id:
            raise HTTPException(status_code=400, detail="Both base_version_id and head_version_id are required.")
        base_ver = db.query(RepositoryVersion).filter(RepositoryVersion.id == payload.base_version_id, RepositoryVersion.project_id == project.id).first()
        head_ver = db.query(RepositoryVersion).filter(RepositoryVersion.id == payload.head_version_id, RepositoryVersion.project_id == project.id).first()
        if not base_ver or not head_ver or not base_ver.storage_path or not head_ver.storage_path:
            raise HTTPException(status_code=404, detail="Snapshot directories not found for selected versions.")
        detection = detect_changes_between_directories(
            Path(base_ver.storage_path),
            Path(head_ver.storage_path),
            ignored_dirs=project.ignored_dirs_json or settings.DEFAULT_IGNORED_DIRS,
        )
        base_ref = base_ver.version_label
        head_ref = head_ver.version_label
        default_title = default_title or f"Snapshot Comparison: {base_ver.version_label} -> {head_ver.version_label}"

    elif payload.compare_mode in ("github_commits", "github_branches", "github_pr"):
        repo = db.query(Repository).filter(Repository.project_id == project.id).first()
        if not repo:
            raise HTTPException(status_code=400, detail="Project is not linked to a GitHub repository.")
        token = decrypt_secret(repo.encrypted_access_token or "") or (
            decrypt_secret(user.encrypted_github_token or "") or None
        )
        gh = GitHubService(access_token=token)
        try:
            if payload.compare_mode == "github_pr":
                if not payload.pr_number:
                    raise HTTPException(status_code=400, detail="pr_number is required for Pull Request analysis.")
                pr = gh.get_pull_request(repo.owner, repo.repo_name, payload.pr_number)
                base_ref = pr["base_sha"]
                head_ref = pr["head_sha"]
                default_title = default_title or f"PR #{pr['number']}: {pr['title']}"
            else:
                if not base_ref or not head_ref:
                    raise HTTPException(status_code=400, detail="Both base_ref and head_ref are required.")
                default_title = default_title or f"Git Compare: {base_ref[:12]} -> {head_ref[:12]}"

            comp = gh.compare_refs(repo.owner, repo.repo_name, base_ref, head_ref)
        except GitHubIntegrationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))

        combined_patch = "\n".join(
            f"--- a/{f.get('previous_filename') or f['filename']}\n+++ b/{f['filename']}\n{f.get('patch', '')}"
            for f in comp["files"]
        )
        detection = detect_changes_from_unified_diff(combined_patch, symbol_dicts)
        # Preserve accurate GitHub additions/deletions even if patch text was empty for binary/large files
        by_path = {cf.file_path: cf for cf in detection.changed_files}
        for gf in comp["files"]:
            fname = gf["filename"]
            if fname not in by_path:
                detection.changed_files.append(
                    ChangedFileDelta(
                        file_path=fname,
                        change_type=gf["status"],
                        previous_path=gf.get("previous_filename"),
                        lines_added=gf["additions"],
                        lines_deleted=gf["deletions"],
                        diff_text=gf.get("patch", ""),
                    )
                )

    elif payload.compare_mode == "unified_diff":
        if not payload.unified_diff or not payload.unified_diff.strip():
            raise HTTPException(status_code=400, detail="unified_diff content is required.")
        detection = detect_changes_from_unified_diff(payload.unified_diff, symbol_dicts)
        default_title = default_title or "Unified Diff Impact Analysis"

    elif payload.compare_mode == "manual_files":
        if not payload.manual_files:
            raise HTTPException(status_code=400, detail="At least one file path must be selected.")
        detection = detect_changes_from_manual_files(payload.manual_files, symbol_dicts)
        default_title = default_title or f"Manual Change Selection ({len(payload.manual_files)} file(s))"
    else:
        raise HTTPException(status_code=400, detail="Unsupported compare_mode.")

    g, by_id, by_uid = load_networkx_from_db(symbols, edges)
    changed_file_paths = [cf.file_path for cf in detection.changed_files]

    impacted_items = analyze_impact(
        g=g,
        symbols_by_uid=by_uid,
        changed_symbols=detection.changed_symbols,
        changed_files=changed_file_paths,
        max_depth=4,
    )

    test_recs, coverage_gaps = recommend_tests_for_change(
        changed_files=changed_file_paths,
        changed_symbols=detection.changed_symbols,
        impacted_items=impacted_items,
        test_files=test_files,
        test_cases=test_cases,
        edges=edges,
        symbols_by_id=by_id,
    )

    prior_high_risk = (
        db.query(RiskAssessment)
        .filter(
            RiskAssessment.project_id == project.id,
            RiskAssessment.risk_category.in_(["high", "critical"]),
        )
        .count()
    )

    risk_result = calculate_risk_assessment(
        change_result=detection,
        impacted_items=impacted_items,
        mapped_test_count=len(test_recs),
        prior_high_risk_count=prior_high_risk,
    )

    # Persist CodeChange and child entities
    summary_payload = dict(detection.summary)
    summary_payload["coverage_gaps"] = coverage_gaps

    code_change = CodeChange(
        project_id=project.id,
        user_id=user.id,
        base_version_id=payload.base_version_id or graph_version_id,
        head_version_id=payload.head_version_id,
        compare_mode=payload.compare_mode,
        title=default_title[:250],
        base_ref=base_ref,
        head_ref=head_ref,
        summary_json=summary_payload,
        changed_files_json=[
            {
                "file_path": cf.file_path,
                "change_type": cf.change_type,
                "previous_path": cf.previous_path,
                "lines_added": cf.lines_added,
                "lines_deleted": cf.lines_deleted,
                "diff_text": cf.diff_text,
                "before_lines": cf.before_lines,
                "after_lines": cf.after_lines,
            }
            for cf in detection.changed_files
        ],
    )
    db.add(code_change)
    db.flush()

    for cs in detection.changed_symbols:
        db.add(
            ChangedSymbol(
                change_id=code_change.id,
                project_id=project.id,
                file_path=cs.file_path,
                symbol_uid=cs.symbol_uid,
                symbol_name=cs.symbol_name[:200],
                symbol_type=cs.symbol_type,
                change_type=cs.change_type,
                lines_added=cs.lines_added,
                lines_deleted=cs.lines_deleted,
                before_signature=cs.before_signature,
                after_signature=cs.after_signature,
                details_json=cs.details,
            )
        )

    for imp in impacted_items:
        db.add(
            ImpactedComponent(
                change_id=code_change.id,
                project_id=project.id,
                symbol_id=imp.symbol_id,
                symbol_uid=imp.symbol_uid,
                component_name=imp.component_name[:250],
                file_path=imp.file_path,
                component_type=imp.component_type,
                impact_level=imp.impact_level,
                impact_category=imp.impact_category,
                distance=imp.distance,
                direction=imp.direction,
                relationship_type=imp.relationship_type,
                dependency_path_json=imp.dependency_path,
                criticality=imp.criticality,
                confidence=imp.confidence,
                evidence=imp.evidence,
                explanation=imp.explanation,
            )
        )

    ra_row = RiskAssessment(
        change_id=code_change.id,
        project_id=project.id,
        overall_score=risk_result.overall_score,
        risk_category=risk_result.risk_category,
        thresholds_json=risk_result.thresholds,
        weights_json=risk_result.weights,
        summary=risk_result.summary,
        recommended_actions_json=risk_result.recommended_actions,
        model_type=risk_result.model_type,
        facts_vs_heuristics_json=risk_result.facts_vs_heuristics,
    )
    db.add(ra_row)
    db.flush()

    for f in risk_result.factors:
        db.add(
            RiskFactor(
                assessment_id=ra_row.id,
                factor_key=f.factor_key,
                factor_name=f.factor_name,
                raw_value=f.raw_value,
                normalized_score=f.normalized_score,
                weight=f.weight,
                weighted_contribution=f.weighted_contribution,
                basis=f.basis,
                explanation=f.explanation,
            )
        )

    for tr in test_recs:
        db.add(
            TestRecommendation(
                change_id=code_change.id,
                project_id=project.id,
                test_case_id=tr.test_case_id,
                test_file_path=tr.test_file_path,
                test_name=tr.test_name,
                framework=tr.framework,
                priority=tr.priority,
                rank_score=tr.rank_score,
                mapping_type=tr.mapping_type,
                reason=tr.reason,
                related_components_json=tr.related_components,
                expected_purpose=tr.expected_purpose,
                is_ai_suggested=False,
            )
        )

    # Add clearly-labeled suggested test scenarios for coverage gaps
    ai_suggestions = suggest_ai_test_scenarios(
        changed_symbols=[
            {"symbol_name": c.symbol_name, "file_path": c.file_path, "symbol_type": c.symbol_type}
            for c in detection.changed_symbols
        ],
        impacted_components=[
            {"component_name": i.component_name, "file_path": i.file_path}
            for i in impacted_items
        ],
        coverage_gaps=coverage_gaps,
    )
    for sug in ai_suggestions:
        db.add(
            TestRecommendation(
                change_id=code_change.id,
                project_id=project.id,
                test_case_id=None,
                test_file_path=sug["test_file_path"],
                test_name=sug["test_name"],
                framework=sug["framework"],
                priority=sug["priority"],
                rank_score=sug["rank_score"],
                mapping_type="ai_suggestion",
                reason=sug["reason"],
                related_components_json=sug["related_components"],
                expected_purpose=sug["expected_purpose"],
                is_ai_suggested=True,
                suggested_scenario_json=sug["suggested_scenario"],
            )
        )

    # Create persistable AnalysisReport
    db.add(
        AnalysisReport(
            project_id=project.id,
            version_id=graph_version_id,
            change_id=code_change.id,
            user_id=user.id,
            title=f"{project.name} — {code_change.title}",
            report_type="change_impact",
            report_data_json={
                "project_name": project.name,
                "change_title": code_change.title,
                "compare_mode": code_change.compare_mode,
                "summary": summary_payload,
                "changed_files": [
                    {
                        "file_path": cf.file_path,
                        "change_type": cf.change_type,
                        "lines_added": cf.lines_added,
                        "lines_deleted": cf.lines_deleted,
                    }
                    for cf in detection.changed_files
                ],
                "impacted_components": [
                    {
                        "component_name": i.component_name,
                        "file_path": i.file_path,
                        "component_type": i.component_type,
                        "impact_level": i.impact_level,
                        "impact_category": i.impact_category,
                        "distance": i.distance,
                        "direction": i.direction,
                        "criticality": i.criticality,
                        "evidence": i.evidence,
                    }
                    for i in impacted_items
                ],
                "risk_assessment": {
                    "overall_score": risk_result.overall_score,
                    "risk_category": risk_result.risk_category,
                    "summary": risk_result.summary,
                    "recommended_actions": risk_result.recommended_actions,
                },
                "test_recommendations": [
                    {
                        "test_name": t.test_name,
                        "test_file_path": t.test_file_path,
                        "framework": t.framework,
                        "priority": t.priority,
                        "mapping_type": t.mapping_type,
                        "reason": t.reason,
                    }
                    for t in test_recs
                ],
            },
            limitations_json=[
                "Impact propagation is bounded by statically resolvable imports, calls, inheritance, and test references.",
                "Dynamic reflection, runtime dependency injection, or external microservice calls without static bindings may not appear.",
            ],
        )
    )

    db.commit()
    db.refresh(code_change)

    record_audit_log(
        db,
        user_id=user.id,
        action="change.compare",
        resource_type="code_change",
        resource_id=code_change.id,
        request=request,
        details={"project_id": project.id, "risk_score": risk_result.overall_score},
    )
    return _serialize_change_detail(code_change, db, coverage_gaps=coverage_gaps)


@router.get("/project/{project_id}")
def list_project_changes(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id, Project.user_id == user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    changes = (
        db.query(CodeChange)
        .filter(CodeChange.project_id == project.id)
        .order_by(CodeChange.created_at.desc())
        .all()
    )
    out = []
    for c in changes:
        ra = db.query(RiskAssessment).filter(RiskAssessment.change_id == c.id).first()
        imp_cnt = db.query(ImpactedComponent).filter(ImpactedComponent.change_id == c.id).count()
        out.append(
            {
                "id": c.id,
                "project_id": c.project_id,
                "title": c.title,
                "compare_mode": c.compare_mode,
                "base_ref": c.base_ref,
                "head_ref": c.head_ref,
                "summary": c.summary_json,
                "impacted_count": imp_cnt,
                "risk_score": ra.overall_score if ra else None,
                "risk_category": ra.risk_category if ra else None,
                "created_at": c.created_at,
            }
        )
    return out


@router.get("/{change_id}", response_model=ChangeAnalysisDetailResponse)
def get_change_analysis(
    change_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    change, _ = _get_owned_change(change_id, user, db)
    return _serialize_change_detail(change, db)


@router.get("/{change_id}/impact")
def get_change_impact(
    change_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    detail = get_change_analysis(change_id, user, db)
    return {
        "change_id": detail.id,
        "impacted_components": detail.impacted_components,
    }


@router.get("/{change_id}/risk")
def get_change_risk(
    change_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    detail = get_change_analysis(change_id, user, db)
    return detail.risk_assessment


@router.get("/{change_id}/tests")
def get_change_tests(
    change_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    detail = get_change_analysis(change_id, user, db)
    return {
        "change_id": detail.id,
        "test_recommendations": detail.test_recommendations,
        "coverage_gaps": detail.coverage_gaps,
    }


@router.get("/{base_change_id}/compare/{head_change_id}")
def compare_historical_changes(
    base_change_id: str,
    head_change_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Workflow E: Compare risk scores and impacted components across two historical analyses."""
    base_c, _ = _get_owned_change(base_change_id, user, db)
    head_c, _ = _get_owned_change(head_change_id, user, db)

    base_ra = db.query(RiskAssessment).filter(RiskAssessment.change_id == base_c.id).first()
    head_ra = db.query(RiskAssessment).filter(RiskAssessment.change_id == head_c.id).first()

    base_imps = {i.symbol_uid: i for i in db.query(ImpactedComponent).filter(ImpactedComponent.change_id == base_c.id).all()}
    head_imps = {i.symbol_uid: i for i in db.query(ImpactedComponent).filter(ImpactedComponent.change_id == head_c.id).all()}

    new_impacts = [head_imps[k].component_name for k in sorted(set(head_imps) - set(base_imps))]
    resolved_impacts = [base_imps[k].component_name for k in sorted(set(base_imps) - set(head_imps))]

    base_score = base_ra.overall_score if base_ra else 0.0
    head_score = head_ra.overall_score if head_ra else 0.0

    return {
        "base_change": {
            "id": base_c.id,
            "title": base_c.title,
            "risk_score": base_score,
            "risk_category": base_ra.risk_category if base_ra else "unknown",
            "impacted_count": len(base_imps),
            "created_at": base_c.created_at,
        },
        "head_change": {
            "id": head_c.id,
            "title": head_c.title,
            "risk_score": head_score,
            "risk_category": head_ra.risk_category if head_ra else "unknown",
            "impacted_count": len(head_imps),
            "created_at": head_c.created_at,
        },
        "risk_score_delta": round(head_score - base_score, 2),
        "new_impacted_components": new_impacts,
        "resolved_impacted_components": resolved_impacts,
    }
