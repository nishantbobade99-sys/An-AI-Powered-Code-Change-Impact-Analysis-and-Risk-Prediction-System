from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.ai_report import AnalysisReport
from app.models.user import User
from app.schemas.ai_report import ReportResponse
from app.services.report_service import (
    export_report_csv,
    export_report_json,
    export_report_pdf,
)

router = APIRouter(prefix="/reports", tags=["Reports & Exports"])


def _to_report_response(r: AnalysisReport) -> ReportResponse:
    return ReportResponse(
        id=r.id,
        project_id=r.project_id,
        version_id=r.version_id,
        change_id=r.change_id,
        title=r.title,
        report_type=r.report_type,
        report_data=r.report_data_json,
        limitations=r.limitations_json,
        created_at=r.created_at,
    )


@router.get("", response_model=List[ReportResponse])
def list_reports(
    project_id: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AnalysisReport).filter(AnalysisReport.user_id == user.id)
    if project_id:
        q = q.filter(AnalysisReport.project_id == project_id)
    rows = q.order_by(AnalysisReport.created_at.desc()).limit(100).all()
    return [_to_report_response(r) for r in rows]


@router.get("/{report_id}", response_model=ReportResponse)
def get_report(
    report_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = (
        db.query(AnalysisReport)
        .filter(AnalysisReport.id == report_id, AnalysisReport.user_id == user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Report not found.")
    return _to_report_response(row)


@router.get("/{report_id}/export")
def export_report(
    report_id: str,
    format: str = Query(default="json", pattern="^(json|csv|pdf)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = (
        db.query(AnalysisReport)
        .filter(AnalysisReport.id == report_id, AnalysisReport.user_id == user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Report not found.")

    payload = {
        "id": row.id,
        "project_id": row.project_id,
        "version_id": row.version_id,
        "change_id": row.change_id,
        "title": row.title,
        "report_type": row.report_type,
        "report_data": row.report_data_json,
        "limitations": row.limitations_json,
        "created_at": row.created_at.isoformat(),
    }

    if format == "json":
        content = export_report_json(payload)
        return Response(
            content=content,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="impactiq-report-{row.id[:8]}.json"'},
        )
    if format == "csv":
        content = export_report_csv(payload)
        return Response(
            content=content,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="impactiq-report-{row.id[:8]}.csv"'},
        )
    content = export_report_pdf(payload)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="impactiq-report-{row.id[:8]}.pdf"'},
    )
