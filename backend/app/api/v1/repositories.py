from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import api_rate_limiter, rate_limit_dependency
from app.core.security import decrypt_secret, encrypt_secret, validate_github_repo_url
from app.models.project import AnalysisJob, Project, Repository, RepositoryVersion
from app.models.user import User
from app.schemas.analysis import AnalysisJobResponse, GitHubAnalyzeRequest, GitHubValidateRequest
from app.services.audit_service import record_audit_log
from app.services.github_service import GitHubIntegrationError, GitHubService
from app.workers.dispatcher import dispatch_project_analysis

router = APIRouter(prefix="/repositories", tags=["GitHub Repositories"])
settings = get_settings()


def _resolve_token(explicit_token: Optional[str], user: User) -> Optional[str]:
    if explicit_token and explicit_token.strip():
        return explicit_token.strip()
    if user.encrypted_github_token:
        return decrypt_secret(user.encrypted_github_token) or None
    return None


def _get_owned_repository(repo_id: str, user: User, db: Session) -> tuple[Repository, Project]:
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found.")
    project = (
        db.query(Project)
        .filter(Project.id == repo.project_id, Project.user_id == user.id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=404, detail="Repository access denied.")
    return repo, project


@router.post(
    "/validate",
    dependencies=[Depends(rate_limit_dependency(api_rate_limiter, "gh_validate"))],
)
def validate_github_repository(
    payload: GitHubValidateRequest,
    user: User = Depends(get_current_user),
):
    try:
        validate_github_repo_url(payload.url, resolve_dns=True)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    gh = GitHubService(access_token=_resolve_token(payload.access_token, user))
    try:
        meta = gh.validate_and_fetch_metadata(payload.url)
        branches = gh.list_branches(meta["owner"], meta["repo_name"], limit=20)
        commits = gh.list_commits(
            meta["owner"], meta["repo_name"], branch=meta["default_branch"], limit=15
        )
        pulls = gh.list_pull_requests(meta["owner"], meta["repo_name"], state="open", limit=15)
        return {
            "valid": True,
            "metadata": meta,
            "branches": branches,
            "commits": commits,
            "pull_requests": pulls,
        }
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@router.post(
    "/analyze",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit_dependency(api_rate_limiter, "gh_analyze"))],
)
def analyze_github_repository(
    payload: GitHubAnalyzeRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        normalized_url, owner, repo_name = validate_github_repo_url(payload.url, resolve_dns=True)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    raw_token = _resolve_token(payload.access_token, user)
    gh = GitHubService(access_token=raw_token)
    try:
        meta = gh.validate_and_fetch_metadata(normalized_url)
        branch = payload.branch or meta["default_branch"]
        commit_sha = payload.commit_sha
        base_commit_sha = None
        source_kind = "github_branch"
        version_label = branch

        if payload.pr_number:
            pr = gh.get_pull_request(owner, repo_name, payload.pr_number)
            source_kind = "github_pr"
            branch = pr["head_ref"]
            commit_sha = pr["head_sha"]
            base_commit_sha = pr["base_sha"]
            version_label = f"PR #{pr['number']} ({pr['head_ref']})"
        elif commit_sha:
            source_kind = "github_commit"
            version_label = f"commit {commit_sha[:7]}"
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    project = Project(
        user_id=user.id,
        name=(payload.project_name or meta["full_name"]).strip(),
        description=meta.get("description") or f"GitHub repository {meta['full_name']}",
        source_type="github",
        default_branch=meta["default_branch"],
        ignored_dirs_json=payload.ignored_dirs or list(settings.DEFAULT_IGNORED_DIRS),
        status="analyzing",
    )
    db.add(project)
    db.flush()

    repo = Repository(
        project_id=project.id,
        provider="github",
        url=normalized_url,
        owner=owner,
        repo_name=repo_name,
        is_private=meta["is_private"],
        default_branch=meta["default_branch"],
        encrypted_access_token=encrypt_secret(payload.access_token.strip())
        if payload.access_token and payload.access_token.strip()
        else None,
        metadata_json=meta,
    )
    db.add(repo)

    version = RepositoryVersion(
        project_id=project.id,
        version_label=version_label,
        source_kind=source_kind,
        commit_sha=commit_sha,
        branch_name=branch,
        pr_number=payload.pr_number,
        base_commit_sha=base_commit_sha,
        upload_status="pending",
    )
    db.add(version)
    db.flush()

    job = AnalysisJob(
        project_id=project.id,
        version_id=version.id,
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

    record_audit_log(
        db,
        user_id=user.id,
        action="repository.analyze",
        resource_type="project",
        resource_id=project.id,
        request=request,
        details={"url": normalized_url, "version_label": version_label},
    )

    return {
        "project_id": project.id,
        "repository_id": repo.id,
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


@router.get("/{repository_id}")
def get_repository(
    repository_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo, _ = _get_owned_repository(repository_id, user, db)
    return {
        "id": repo.id,
        "project_id": repo.project_id,
        "provider": repo.provider,
        "url": repo.url,
        "owner": repo.owner,
        "repo_name": repo.repo_name,
        "is_private": repo.is_private,
        "default_branch": repo.default_branch,
        "metadata": repo.metadata_json,
    }


@router.get("/{repository_id}/branches")
def get_repository_branches(
    repository_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo, _ = _get_owned_repository(repository_id, user, db)
    token = decrypt_secret(repo.encrypted_access_token or "") or _resolve_token(None, user)
    gh = GitHubService(access_token=token)
    try:
        return {"branches": gh.list_branches(repo.owner, repo.repo_name)}
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/{repository_id}/commits")
def get_repository_commits(
    repository_id: str,
    branch: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo, _ = _get_owned_repository(repository_id, user, db)
    token = decrypt_secret(repo.encrypted_access_token or "") or _resolve_token(None, user)
    gh = GitHubService(access_token=token)
    try:
        return {"commits": gh.list_commits(repo.owner, repo.repo_name, branch=branch or repo.default_branch)}
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/{repository_id}/pulls")
def get_repository_pulls(
    repository_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo, _ = _get_owned_repository(repository_id, user, db)
    token = decrypt_secret(repo.encrypted_access_token or "") or _resolve_token(None, user)
    gh = GitHubService(access_token=token)
    try:
        return {"pull_requests": gh.list_pull_requests(repo.owner, repo.repo_name)}
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
