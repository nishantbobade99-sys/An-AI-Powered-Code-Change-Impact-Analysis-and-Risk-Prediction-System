from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai.assistant import build_structured_evidence, generate_ai_explanation
from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.rate_limit import api_rate_limiter, rate_limit_dependency
from app.models.ai_report import AIExplanation
from app.models.code import DetectedFramework, ProjectLanguage, ProjectSymbol
from app.models.impact import CodeChange, ImpactedComponent, RiskAssessment, RiskFactor
from app.models.project import Project, RepositoryVersion
from app.models.user import User
from app.schemas.ai_report import AIChatRequest, AIExplainRequest, AIExplanationResponse

router = APIRouter(prefix="/ai", tags=["AI Explanation Engine"])


def _assemble_project_evidence(
    project: Project,
    change_id: Optional[str],
    db: Session,
) -> dict:
    vid = project.latest_version_id
    languages = []
    frameworks = []
    top_nodes = []
    api_endpoints = []

    if vid:
        ver = db.query(RepositoryVersion).filter(RepositoryVersion.id == vid).first()
        if ver and ver.summary_json:
            top_nodes = ver.summary_json.get("graph_metrics", {}).get("top_central_nodes", [])
        languages = [
            {"language": l.language, "file_count": l.file_count, "percentage": l.percentage}
            for l in db.query(ProjectLanguage).filter(ProjectLanguage.version_id == vid).all()
        ]
        frameworks = [
            {"name": f.name, "category": f.category, "evidence_file": f.evidence_file}
            for f in db.query(DetectedFramework).filter(DetectedFramework.version_id == vid).all()
        ]
        api_endpoints = [
            {"name": s.name, "file_path": s.file_path, "start_line": s.start_line}
            for s in db.query(ProjectSymbol)
            .filter(ProjectSymbol.version_id == vid, ProjectSymbol.symbol_type == "api_endpoint")
            .all()
        ]

    change_summary = None
    impacted_components = None
    risk_payload = None
    coverage_gaps = None

    target_change_id = change_id
    if not target_change_id:
        latest_change = (
            db.query(CodeChange)
            .filter(CodeChange.project_id == project.id)
            .order_by(CodeChange.created_at.desc())
            .first()
        )
        if latest_change:
            target_change_id = latest_change.id

    if target_change_id:
        change = (
            db.query(CodeChange)
            .filter(CodeChange.id == target_change_id, CodeChange.project_id == project.id)
            .first()
        )
        if change:
            change_summary = change.summary_json
            coverage_gaps = change.summary_json.get("coverage_gaps", [])
            impacted_components = [
                {
                    "component_name": i.component_name,
                    "file_path": i.file_path,
                    "impact_level": i.impact_level,
                    "impact_category": i.impact_category,
                    "distance": i.distance,
                    "direction": i.direction,
                    "criticality": i.criticality,
                    "dependency_path": i.dependency_path_json,
                }
                for i in db.query(ImpactedComponent)
                .filter(ImpactedComponent.change_id == change.id)
                .all()
            ]
            ra = db.query(RiskAssessment).filter(RiskAssessment.change_id == change.id).first()
            if ra:
                factors = db.query(RiskFactor).filter(RiskFactor.assessment_id == ra.id).all()
                risk_payload = {
                    "overall_score": ra.overall_score,
                    "risk_category": ra.risk_category,
                    "factors": [
                        {
                            "factor_name": f.factor_name,
                            "normalized_score": f.normalized_score,
                            "weight": f.weight,
                            "basis": f.basis,
                        }
                        for f in factors
                    ],
                }

    return build_structured_evidence(
        project_name=project.name,
        languages=languages,
        frameworks=frameworks,
        top_nodes=top_nodes,
        api_endpoints=api_endpoints,
        change_summary=change_summary,
        impacted_components=impacted_components,
        risk_assessment=risk_payload,
        coverage_gaps=coverage_gaps,
    )


@router.post(
    "/explain",
    response_model=AIExplanationResponse,
    dependencies=[Depends(rate_limit_dependency(api_rate_limiter, "ai_explain"))],
)
def explain_analysis(
    payload: AIExplainRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == payload.project_id, Project.user_id == user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    evidence = _assemble_project_evidence(project, payload.change_id, db)
    question = f"Explain {payload.query_type} for {project.name}"
    if payload.target_symbol_uid:
        question += f" focusing on {payload.target_symbol_uid}"

    result = generate_ai_explanation(payload.query_type, evidence, question=question)
    row = AIExplanation(
        project_id=project.id,
        change_id=payload.change_id,
        user_id=user.id,
        query_type=payload.query_type,
        prompt_summary=question[:400],
        response_text=result["response_text"],
        citations_json=result["citations"],
        provider=result["provider"],
        model=result["model"],
        status=result["status"],
        token_usage_json=result["token_usage"],
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    return AIExplanationResponse(
        id=row.id,
        project_id=row.project_id,
        change_id=row.change_id,
        query_type=row.query_type,
        prompt_summary=row.prompt_summary,
        response_text=row.response_text,
        citations=row.citations_json,
        provider=row.provider,
        model=row.model,
        status=row.status,
        created_at=row.created_at,
    )


@router.post(
    "/chat",
    response_model=AIExplanationResponse,
    dependencies=[Depends(rate_limit_dependency(api_rate_limiter, "ai_chat"))],
)
def chat_with_project(
    payload: AIChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == payload.project_id, Project.user_id == user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    evidence = _assemble_project_evidence(project, payload.change_id, db)
    result = generate_ai_explanation("chat", evidence, question=payload.question)

    row = AIExplanation(
        project_id=project.id,
        change_id=payload.change_id,
        user_id=user.id,
        query_type="chat",
        prompt_summary=payload.question[:400],
        response_text=result["response_text"],
        citations_json=result["citations"],
        provider=result["provider"],
        model=result["model"],
        status=result["status"],
        token_usage_json=result["token_usage"],
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    return AIExplanationResponse(
        id=row.id,
        project_id=row.project_id,
        change_id=row.change_id,
        query_type=row.query_type,
        prompt_summary=row.prompt_summary,
        response_text=row.response_text,
        citations=row.citations_json,
        provider=row.provider,
        model=row.model,
        status=row.status,
        created_at=row.created_at,
    )


@router.get("/history/{project_id}", response_model=List[AIExplanationResponse])
def get_ai_history(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id, Project.user_id == user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    rows = (
        db.query(AIExplanation)
        .filter(AIExplanation.project_id == project.id)
        .order_by(AIExplanation.created_at.desc())
        .limit(30)
        .all()
    )
    return [
        AIExplanationResponse(
            id=r.id,
            project_id=r.project_id,
            change_id=r.change_id,
            query_type=r.query_type,
            prompt_summary=r.prompt_summary,
            response_text=r.response_text,
            citations=r.citations_json,
            provider=r.provider,
            model=r.model,
            status=r.status,
            created_at=r.created_at,
        )
        for r in rows
    ]
