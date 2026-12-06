from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "ImpactIQ"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str = "impactiq-dev-secret-key-please-override-in-production-32chars"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24
    TOKEN_ENCRYPTION_KEY: str = ""

    # Default to local SQLite file if DATABASE_URL is not overridden with PostgreSQL
    DATABASE_URL: str = "sqlite:///./impactiq_dev.db"

    TASK_RUNNER: str = "local"  # "local" | "celery"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    FRONTEND_ORIGIN: str = "http://localhost:5173"
    CORS_ORIGINS: List[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
        ]
    )

    STORAGE_DIR: str = "./storage"
    MAX_ZIP_SIZE_MB: int = 50
    MAX_EXTRACTED_SIZE_MB: int = 200
    MAX_FILES_COUNT: int = 5000
    MAX_NESTING_DEPTH: int = 25
    TEMP_RETENTION_HOURS: int = 24

    DEFAULT_IGNORED_DIRS: List[str] = Field(
        default_factory=lambda: [
            ".git",
            "node_modules",
            "venv",
            ".venv",
            "__pycache__",
            "dist",
            "build",
            "coverage",
            ".next",
            "vendor",
            "target",
            ".pytest_cache",
            ".mypy_cache",
            ".idea",
            ".vscode",
        ]
    )

    GITHUB_API_BASE_URL: str = "https://api.github.com"
    GITHUB_MAX_REPO_SIZE_KB: int = 250_000
    GITHUB_REQUEST_TIMEOUT_SECONDS: int = 25

    AI_PROVIDER: str = "disabled"  # "openai" | "gemini" | "anthropic" | "disabled"
    AI_API_KEY: str = ""
    AI_MODEL: str = "gpt-4o-mini"
    AI_BASE_URL: str = ""
    AI_TIMEOUT_SECONDS: int = 30
    AI_MAX_CONTEXT_CHARS: int = 24000

    ALLOW_SANDBOX_TEST_EXECUTION: bool = False
    TEST_SANDBOX_IMAGE: str = "python:3.12-slim"
    TEST_EXECUTION_TIMEOUT_SECONDS: int = 30

    # Configurable Risk Model Weights
    RISK_WEIGHT_DEPENDENCY_IMPACT: float = 0.30
    RISK_WEIGHT_CHANGE_COMPLEXITY: float = 0.20
    RISK_WEIGHT_CRITICALITY: float = 0.25
    RISK_WEIGHT_TEST_DEFICIT: float = 0.15
    RISK_WEIGHT_HISTORICAL: float = 0.10

    # Configurable Risk Category Thresholds
    RISK_THRESHOLD_MEDIUM: int = 30
    RISK_THRESHOLD_HIGH: int = 60
    RISK_THRESHOLD_CRITICAL: int = 80

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v):
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        return v

    @property
    def storage_path(self) -> Path:
        path = Path(self.STORAGE_DIR).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
