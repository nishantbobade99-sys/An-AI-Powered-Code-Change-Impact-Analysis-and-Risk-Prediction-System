from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from app.core.config import get_settings
from app.services.project_pipeline import run_project_analysis_pipeline

settings = get_settings()

_LOCAL_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="impactiq-worker")


def dispatch_project_analysis(job_id: str) -> str | None:
    """
    Dispatch background project analysis via Celery+Redis when configured,
    or via local ThreadPoolExecutor for zero-dependency single-node dev.
    """
    if settings.TASK_RUNNER.lower() == "celery":
        from app.workers.tasks import run_project_analysis_task

        async_result = run_project_analysis_task.delay(job_id)
        return async_result.id

    _LOCAL_EXECUTOR.submit(run_project_analysis_pipeline, job_id)
    return f"local-{job_id}"
