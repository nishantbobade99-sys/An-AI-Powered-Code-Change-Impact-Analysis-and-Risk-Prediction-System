from __future__ import annotations

from app.services.project_pipeline import run_project_analysis_pipeline
from app.workers.celery_app import celery_app


@celery_app.task(bind=True, max_retries=2, default_retry_delay=5)
def run_project_analysis_task(self, job_id: str) -> str:
    try:
        run_project_analysis_pipeline(job_id)
        return job_id
    except Exception as exc:
        raise self.retry(exc=exc)
