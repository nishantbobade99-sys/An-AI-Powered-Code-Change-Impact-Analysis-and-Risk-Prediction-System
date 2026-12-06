from __future__ import annotations

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_user_sse
from app.core.database import SessionLocal, get_db
from app.models.ai_report import AnalysisReport
from app.models.project import AnalysisJob, Project
from app.models.user import User
from app.schemas.analysis import AnalysisJobResponse
from app.workers.dispatcher import dispatch_project_analysis

router = APIRouter(prefix="/analysis", tags=["Analysis Jobs"])


class TriggerAnalysisRequest(BaseModel):
    project_id: str
    version_id: Optional[str] = None


def _to_job_response(job: AnalysisJob) -> AnalysisJobResponse:
    return AnalysisJobResponse(
        id=job.id,
        project_id=job.project_id,
        version_id=job.version_id,
        job_type=job.job_type,
        status=job.status,
        current_stage=job.current_stage,
        progress_percent=job.progress_percent,
        stages=list(job.stages_json or []),
        error_message=job.error_message,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
    )


def _get_owned_job(job_id: str, user: User, db: Session) -> AnalysisJob:
    job = (
        db.query(AnalysisJob)
        .filter(AnalysisJob.id == job_id, AnalysisJob.user_id == user.id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=404, detail="Analysis job not found.")
    return job


@router.post("", response_model=AnalysisJobResponse, status_code=status.HTTP_202_ACCEPTED)
def trigger_analysis(
    payload: TriggerAnalysisRequest,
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
    vid = payload.version_id or project.latest_version_id
    if not vid:
        raise HTTPException(status_code=400, detail="Project has no repository version to analyze.")

    job = AnalysisJob(
        project_id=project.id,
        version_id=vid,
        user_id=user.id,
        job_type="project_scan",
        status="queued",
        current_stage="Receiving project",
        progress_percent=5,
        stages_json=[],
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    task_id = dispatch_project_analysis(job.id)
    if task_id:
        job.celery_task_id = task_id
        db.commit()
    return _to_job_response(job)


@router.get("/{analysis_id}", response_model=AnalysisJobResponse)
def get_analysis_job(
    analysis_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _get_owned_job(analysis_id, user, db)
    return _to_job_response(job)


@router.get("/{analysis_id}/status", response_model=AnalysisJobResponse)
def get_analysis_status(
    analysis_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _get_owned_job(analysis_id, user, db)
    return _to_job_response(job)


@router.get("/{analysis_id}/stream")
async def stream_analysis_progress(
    analysis_id: str,
    user: User = Depends(get_current_user_sse),
):
    async def event_generator():
        last_key = None
        for _ in range(180):
            db = SessionLocal()
            try:
                job = (
                    db.query(AnalysisJob)
                    .filter(AnalysisJob.id == analysis_id, AnalysisJob.user_id == user.id)
                    .first()
                )
                if not job:
                    yield f"event: error\ndata: {json.dumps({'detail': 'Job not found'})}\n\n"
                    return
                payload = {
                    "id": job.id,
                    "project_id": job.project_id,
                    "version_id": job.version_id,
                    "status": job.status,
                    "current_stage": job.current_stage,
                    "progress_percent": job.progress_percent,
                    "error_message": job.error_message,
                }
                key = (job.status, job.current_stage, job.progress_percent)
                if key != last_key:
                    last_key = key
                    yield f"data: {json.dumps(payload)}\n\n"
                if job.status in ("completed", "failed", "cancelled"):
                    return
            finally:
                db.close()
            await asyncio.sleep(0.4)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/{analysis_id}/cancel", response_model=AnalysisJobResponse)
def cancel_analysis_job(
    analysis_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _get_owned_job(analysis_id, user, db)
    if job.status in ("completed", "failed", "cancelled"):
        return _to_job_response(job)
    job.cancel_requested = True
    if job.status == "queued":
        job.status = "cancelled"
        job.current_stage = "Cancelled"
    db.commit()
    db.refresh(job)
    return _to_job_response(job)


@router.post("/{analysis_id}/retry", response_model=AnalysisJobResponse)
def retry_analysis_job(
    analysis_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    old_job = _get_owned_job(analysis_id, user, db)
    new_job = AnalysisJob(
        project_id=old_job.project_id,
        version_id=old_job.version_id,
        user_id=user.id,
        job_type=old_job.job_type,
        status="queued",
        current_stage="Receiving project",
        progress_percent=5,
        stages_json=[],
    )
    db.add(new_job)
    db.commit()
    db.refresh(new_job)

    task_id = dispatch_project_analysis(new_job.id)
    if task_id:
        new_job.celery_task_id = task_id
        db.commit()
    return _to_job_response(new_job)


@router.get("/{analysis_id}/report")
def get_analysis_report(
    analysis_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = _get_owned_job(analysis_id, user, db)
    report = (
        db.query(AnalysisReport)
        .filter(
            AnalysisReport.project_id == job.project_id,
            AnalysisReport.version_id == job.version_id,
        )
        .order_by(AnalysisReport.created_at.desc())
        .first()
    )
    if not report:
        raise HTTPException(status_code=404, detail="Report not yet generated.")
    return {
        "id": report.id,
        "project_id": report.project_id,
        "version_id": report.version_id,
        "title": report.title,
        "report_type": report.report_type,
        "report_data": report.report_data_json,
        "limitations": report.limitations_json,
        "created_at": report.created_at,
    }
