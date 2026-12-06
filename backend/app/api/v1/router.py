from fastapi import APIRouter

from app.api.v1 import ai, analysis, auth, changes, projects, reports, repositories, testing, uploads

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(repositories.router)
api_router.include_router(uploads.router)
api_router.include_router(analysis.router)
api_router.include_router(changes.router)
api_router.include_router(testing.router)
api_router.include_router(ai.router)
api_router.include_router(reports.router)
