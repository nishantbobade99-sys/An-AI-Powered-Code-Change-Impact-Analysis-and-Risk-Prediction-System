from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.impact import CodeChange
from app.models.project import Project, RepositoryVersion
from app.models.testing import TestExecutionResult, TestRecommendation
from app.models.user import User
from app.schemas.ai_report import TestExecuteRequest
from app.testing.test_engine import RecommendedTestItem, execute_tests_isolated

router = APIRouter(prefix="/tests", tags=["Test Intelligence"])


class RecommendTestsBody(BaseModel):
    change_id: str


@router.post("/recommend")
def get_test_recommendations(
    payload: RecommendTestsBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    change = db.query(CodeChange).filter(CodeChange.id == payload.change_id).first()
    if not change:
        raise HTTPException(status_code=404, detail="Change analysis not found.")
    project = db.query(Project).filter(Project.id == change.project_id, Project.user_id == user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Access denied.")

    recs = (
        db.query(TestRecommendation)
        .filter(TestRecommendation.change_id == change.id)
        .order_by(TestRecommendation.rank_score.desc())
        .all()
    )
    return {
        "change_id": change.id,
        "recommendations": [
            {
                "id": r.id,
                "test_file_path": r.test_file_path,
                "test_name": r.test_name,
                "framework": r.framework,
                "priority": r.priority,
                "rank_score": r.rank_score,
                "mapping_type": r.mapping_type,
                "reason": r.reason,
                "related_components": r.related_components_json,
                "expected_purpose": r.expected_purpose,
                "is_ai_suggested": r.is_ai_suggested,
                "suggested_scenario": r.suggested_scenario_json,
            }
            for r in recs
        ],
        "coverage_gaps": change.summary_json.get("coverage_gaps", []),
    }


@router.post("/execute")
def execute_recommended_tests(
    payload: TestExecuteRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    change = db.query(CodeChange).filter(CodeChange.id == payload.change_id).first()
    if not change:
        raise HTTPException(status_code=404, detail="Change analysis not found.")
    project = db.query(Project).filter(Project.id == change.project_id, Project.user_id == user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Access denied.")

    query = db.query(TestRecommendation).filter(
        TestRecommendation.change_id == change.id,
        TestRecommendation.is_ai_suggested.is_(False),
    )
    if payload.recommendation_ids:
        query = query.filter(TestRecommendation.id.in_(payload.recommendation_ids))
    recs = query.all()

    vid = change.head_version_id or change.base_version_id or project.latest_version_id
    ver = db.query(RepositoryVersion).filter(RepositoryVersion.id == vid).first() if vid else None
    ws_path = Path(ver.storage_path) if (ver and ver.storage_path) else None

    items = [
        RecommendedTestItem(
            test_case_id=r.test_case_id,
            test_file_path=r.test_file_path,
            test_name=r.test_name,
            framework=r.framework,
            priority=r.priority,
            rank_score=r.rank_score,
            mapping_type=r.mapping_type,
            reason=r.reason,
            related_components=r.related_components_json,
            expected_purpose=r.expected_purpose,
        )
        for r in recs
    ]
    exec_results = execute_tests_isolated(ws_path, items)

    saved = []
    for idx, res in enumerate(exec_results):
        rec_id = recs[idx].id if idx < len(recs) else None
        row = TestExecutionResult(
            change_id=change.id,
            project_id=project.id,
            user_id=user.id,
            recommendation_id=rec_id,
            status=res["status"],
            exit_code=res["exit_code"],
            duration_ms=res["duration_ms"],
            stdout=res["stdout"],
            stderr=res["stderr"],
            sandbox_mode=res["sandbox_mode"],
        )
        db.add(row)
        saved.append(res)
    db.commit()
    return {"change_id": change.id, "results": saved}


@router.get("/executions/{change_id}")
def list_test_executions(
    change_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    change = db.query(CodeChange).filter(CodeChange.id == change_id).first()
    if not change:
        raise HTTPException(status_code=404, detail="Change analysis not found.")
    project = db.query(Project).filter(Project.id == change.project_id, Project.user_id == user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Access denied.")

    rows = (
        db.query(TestExecutionResult)
        .filter(TestExecutionResult.change_id == change.id)
        .order_by(TestExecutionResult.executed_at.desc())
        .all()
    )
    return [
        {
            "id": r.id,
            "status": r.status,
            "exit_code": r.exit_code,
            "duration_ms": r.duration_ms,
            "stdout": r.stdout,
            "stderr": r.stderr,
            "sandbox_mode": r.sandbox_mode,
            "executed_at": r.executed_at,
        }
        for r in rows
    ]
