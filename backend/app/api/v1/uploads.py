from __future__ import annotations

import json
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_dependency, upload_rate_limiter
from app.models.project import AnalysisJob, Project, RepositoryVersion
from app.models.user import User
from app.schemas.analysis import AnalysisJobResponse
from app.services.audit_service import record_audit_log
from app.services.zip_service import ZipSecurityError, extract_zip_securely
from app.workers.dispatcher import dispatch_project_analysis

router = APIRouter(prefix="/uploads", tags=["ZIP Uploads"])
settings = get_settings()


@router.post(
    "/zip",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit_dependency(upload_rate_limiter, "zip_upload"))],
)
async def upload_zip_project(
    request: Request,
    file: UploadFile = File(...),
    project_name: Optional[str] = Form(default=None),
    description: Optional[str] = Form(default=None),
    project_id: Optional[str] = Form(default=None),
    version_label: Optional[str] = Form(default=None),
    ignored_dirs: Optional[str] = Form(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    raw_bytes = await file.read()
    filename = file.filename or "project.zip"

    parsed_ignored: Optional[List[str]] = None
    if ignored_dirs:
        try:
            cand = json.loads(ignored_dirs)
            if isinstance(cand, list):
                parsed_ignored = [str(x).strip() for x in cand if str(x).strip()]
        except json.JSONDecodeError:
            parsed_ignored = [x.strip() for x in ignored_dirs.split(",") if x.strip()]

    if project_id:
        project = (
            db.query(Project)
            .filter(Project.id == project_id, Project.user_id == user.id)
            .first()
        )
        if not project:
            raise HTTPException(status_code=404, detail="Target project not found.")
        ignored_list = parsed_ignored or project.ignored_dirs_json or list(settings.DEFAULT_IGNORED_DIRS)
    else:
        inferred_name = (project_name or filename.rsplit(".", 1)[0] or "Uploaded Project").strip()
        ignored_list = parsed_ignored or list(settings.DEFAULT_IGNORED_DIRS)
        project = Project(
            user_id=user.id,
            name=inferred_name[:200],
            description=description,
            source_type="zip",
            ignored_dirs_json=ignored_list,
            status="analyzing",
        )
        db.add(project)
        db.flush()

    existing_versions_count = (
        db.query(RepositoryVersion).filter(RepositoryVersion.project_id == project.id).count()
    )
    label = (version_label or f"v{existing_versions_count + 1}.0 ({filename})").strip()[:150]

    version = RepositoryVersion(
        project_id=project.id,
        version_label=label,
        source_kind="zip_upload",
        upload_status="extracting",
    )
    db.add(version)
    db.flush()

    try:
        extracted = extract_zip_securely(
            file_bytes=raw_bytes,
            filename=filename,
            project_id=project.id,
            version_id=version.id,
            ignored_dirs=ignored_list,
        )
    except ZipSecurityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    version.storage_path = str(extracted.project_root)
    version.archive_hash = extracted.archive_hash
    version.file_count = extracted.file_count
    version.total_size_bytes = extracted.total_size_bytes
    version.upload_status = "ready"

    job = AnalysisJob(
        project_id=project.id,
        version_id=version.id,
        user_id=user.id,
        job_type="project_scan",
        status="queued",
        current_stage="Receiving project",
        progress_percent=10,
        stages_json=[],
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    task_id = dispatch_project_analysis(job.id)
    if task_id:
        job.celery_task_id = task_id
        db.commit()

    record_audit_log(
        db,
        user_id=user.id,
        action="upload.zip",
        resource_type="project",
        resource_id=project.id,
        request=request,
        details={"filename": filename, "version_id": version.id, "files": extracted.file_count},
    )

    return {
        "upload_id": job.id,
        "project_id": project.id,
        "version_id": version.id,
        "job": AnalysisJobResponse(
            id=job.id,
            project_id=job.project_id,
            version_id=job.version_id,
            job_type=job.job_type,
            status=job.status,
            current_stage=job.current_stage,
            progress_percent=job.progress_percent,
            stages=job.stages_json,
            error_message=job.error_message,
            started_at=job.started_at,
            completed_at=job.completed_at,
            created_at=job.created_at,
        ),
    }


@router.get("/{upload_id}/status", response_model=AnalysisJobResponse)
def get_upload_status(
    upload_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = (
        db.query(AnalysisJob)
        .filter(AnalysisJob.id == upload_id, AnalysisJob.user_id == user.id)
        .first()
    )
    if not job:
        raise HTTPException(status_code=404, detail="Upload job not found.")
    return AnalysisJobResponse(
        id=job.id,
        project_id=job.project_id,
        version_id=job.version_id,
        job_type=job.job_type,
        status=job.status,
        current_stage=job.current_stage,
        progress_percent=job.progress_percent,
        stages=job.stages_json,
        error_message=job.error_message,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
    )
