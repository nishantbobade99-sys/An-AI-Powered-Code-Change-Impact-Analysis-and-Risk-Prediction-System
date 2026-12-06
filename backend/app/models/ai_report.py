from __future__ import annotations

from typing import Optional

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, JSONBCompat
from app.models.base import TimestampMixin, new_uuid


class AIExplanation(Base, TimestampMixin):
    __tablename__ = "ai_explanations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    change_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("code_changes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    query_type: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt_summary: Mapped[str] = mapped_column(Text, nullable=False)
    response_text: Mapped[str] = mapped_column(Text, nullable=False)
    citations_json: Mapped[list] = mapped_column(JSONBCompat, default=list, nullable=False)
    provider: Mapped[str] = mapped_column(String(48), default="disabled", nullable=False)
    model: Mapped[str] = mapped_column(String(100), default="none", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="generated", nullable=False)
    token_usage_json: Mapped[dict] = mapped_column(JSONBCompat, default=dict, nullable=False)


class AnalysisReport(Base, TimestampMixin):
    __tablename__ = "analysis_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="SET NULL"), nullable=True
    )
    change_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("code_changes.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    report_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # project_overview | change_impact
    report_data_json: Mapped[dict] = mapped_column(JSONBCompat, default=dict, nullable=False)
    limitations_json: Mapped[list] = mapped_column(JSONBCompat, default=list, nullable=False)
