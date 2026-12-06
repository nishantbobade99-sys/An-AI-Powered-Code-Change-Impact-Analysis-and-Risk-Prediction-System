from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import Base, engine
import app.models  # noqa: F401 - ensure all SQLAlchemy models are registered
from app.utils.files import cleanup_expired_workspaces

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure database schema tables exist in dev environments and clean stale temp files
    Base.metadata.create_all(bind=engine)
    cleanup_expired_workspaces()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description="AI-Powered Code Change Impact Analysis and Risk Prediction System",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["Health"])
def health_check():
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "task_runner": settings.TASK_RUNNER,
        "ai_provider": settings.AI_PROVIDER,
    }
