from __future__ import annotations

from typing import Optional

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, JSONBCompat
from app.models.base import TimestampMixin, new_uuid


class CodeChange(Base, TimestampMixin):
    __tablename__ = "code_changes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    base_version_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="SET NULL"), nullable=True
    )
    head_version_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="SET NULL"), nullable=True
    )
    compare_mode: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # github_commits | github_branches | github_pr | zip_snapshots | manual_files | unified_diff
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    base_ref: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    head_ref: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    summary_json: Mapped[dict] = mapped_column(JSONBCompat, default=dict, nullable=False)
    changed_files_json: Mapped[list] = mapped_column(JSONBCompat, default=list, nullable=False)

    changed_symbols = relationship(
        "ChangedSymbol", back_populates="code_change", cascade="all, delete-orphan"
    )
    impacted_components = relationship(
        "ImpactedComponent", back_populates="code_change", cascade="all, delete-orphan"
    )
    risk_assessment = relationship(
        "RiskAssessment",
        back_populates="code_change",
        uselist=False,
        cascade="all, delete-orphan",
    )


class ChangedSymbol(Base, TimestampMixin):
    __tablename__ = "changed_symbols"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    change_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("code_changes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    symbol_uid: Mapped[str] = mapped_column(String(512), nullable=False)
    symbol_name: Mapped[str] = mapped_column(String(200), nullable=False)
    symbol_type: Mapped[str] = mapped_column(String(32), nullable=False)
    change_type: Mapped[str] = mapped_column(
        String(24), nullable=False
    )  # added | modified | deleted
    lines_added: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lines_deleted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    before_signature: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    after_signature: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    details_json: Mapped[dict] = mapped_column(JSONBCompat, default=dict, nullable=False)

    code_change = relationship("CodeChange", back_populates="changed_symbols")


class ImpactedComponent(Base, TimestampMixin):
    __tablename__ = "impacted_components"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    change_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("code_changes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    symbol_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("project_symbols.id", ondelete="SET NULL"), nullable=True
    )
    symbol_uid: Mapped[str] = mapped_column(String(512), nullable=False)
    component_name: Mapped[str] = mapped_column(String(250), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    component_type: Mapped[str] = mapped_column(String(32), nullable=False)
    impact_level: Mapped[str] = mapped_column(String(24), nullable=False)  # direct | indirect
    impact_category: Mapped[str] = mapped_column(
        String(48), nullable=False
    )  # direct_impact | indirect_impact | dependency_impact | api_impact | database_impact | test_impact | cross_module_impact
    distance: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    direction: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # upstream_caller | downstream_callee | bidirectional
    relationship_type: Mapped[str] = mapped_column(String(32), nullable=False)
    dependency_path_json: Mapped[list] = mapped_column(JSONBCompat, default=list, nullable=False)
    criticality: Mapped[str] = mapped_column(String(24), default="medium", nullable=False)
    confidence: Mapped[str] = mapped_column(String(24), default="confirmed", nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)

    code_change = relationship("CodeChange", back_populates="impacted_components")


class RiskAssessment(Base, TimestampMixin):
    __tablename__ = "risk_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    change_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("code_changes.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    overall_score: Mapped[float] = mapped_column(Float, nullable=False)
    risk_category: Mapped[str] = mapped_column(
        String(24), nullable=False
    )  # low | medium | high | critical
    thresholds_json: Mapped[dict] = mapped_column(JSONBCompat, default=dict, nullable=False)
    weights_json: Mapped[dict] = mapped_column(JSONBCompat, default=dict, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_actions_json: Mapped[list] = mapped_column(JSONBCompat, default=list, nullable=False)
    model_type: Mapped[str] = mapped_column(
        String(48), default="deterministic_baseline_v1", nullable=False
    )
    facts_vs_heuristics_json: Mapped[dict] = mapped_column(
        JSONBCompat, default=dict, nullable=False
    )

    code_change = relationship("CodeChange", back_populates="risk_assessment")
    factors = relationship(
        "RiskFactor", back_populates="assessment", cascade="all, delete-orphan"
    )


class RiskFactor(Base, TimestampMixin):
    __tablename__ = "risk_factors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    assessment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    factor_key: Mapped[str] = mapped_column(String(64), nullable=False)
    factor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    raw_value: Mapped[float] = mapped_column(Float, nullable=False)
    normalized_score: Mapped[float] = mapped_column(Float, nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False)
    weighted_contribution: Mapped[float] = mapped_column(Float, nullable=False)
    basis: Mapped[str] = mapped_column(
        String(32), default="measured_fact", nullable=False
    )  # measured_fact | heuristic_estimate
    explanation: Mapped[str] = mapped_column(Text, nullable=False)

    assessment = relationship("RiskAssessment", back_populates="factors")
