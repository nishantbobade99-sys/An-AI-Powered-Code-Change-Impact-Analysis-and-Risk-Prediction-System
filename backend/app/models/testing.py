from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, JSONBCompat
from app.models.base import TimestampMixin, new_uuid, utcnow


class TestFile(Base, TimestampMixin):
    __tablename__ = "test_files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("project_files.id", ondelete="SET NULL"), nullable=True
    )
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    framework: Mapped[str] = mapped_column(
        String(32), default="unknown", nullable=False
    )  # pytest | unittest | jest | vitest | junit | unknown
    test_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class TestCase(Base, TimestampMixin):
    __tablename__ = "test_cases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    test_file_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("test_files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    symbol_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("project_symbols.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    qualified_name: Mapped[str] = mapped_column(String(400), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    mapped_targets_json: Mapped[list] = mapped_column(JSONBCompat, default=list, nullable=False)


class TestRecommendation(Base, TimestampMixin):
    __tablename__ = "test_recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    change_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("code_changes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    test_case_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("test_cases.id", ondelete="SET NULL"), nullable=True
    )
    test_file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    test_name: Mapped[str] = mapped_column(String(250), nullable=False)
    framework: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    priority: Mapped[str] = mapped_column(
        String(24), nullable=False
    )  # critical | high | medium | low
    rank_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mapping_type: Mapped[str] = mapped_column(
        String(24), default="inferred", nullable=False
    )  # confirmed | inferred | ai_suggestion
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    related_components_json: Mapped[list] = mapped_column(JSONBCompat, default=list, nullable=False)
    expected_purpose: Mapped[str] = mapped_column(Text, nullable=False)
    is_ai_suggested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    suggested_scenario_json: Mapped[Optional[dict]] = mapped_column(JSONBCompat, nullable=True)


class TestExecutionResult(Base, TimestampMixin):
    __tablename__ = "test_execution_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    change_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("code_changes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    recommendation_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("test_recommendations.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False
    )  # passed | failed | skipped | not_executed | error
    exit_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stdout: Mapped[str] = mapped_column(Text, default="", nullable=False)
    stderr: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sandbox_mode: Mapped[str] = mapped_column(String(48), default="disabled", nullable=False)
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
