from __future__ import annotations

from typing import Optional

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, JSONBCompat
from app.models.base import TimestampMixin, new_uuid


class ProjectFile(Base, TimestampMixin):
    __tablename__ = "project_files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    language: Mapped[str] = mapped_column(String(48), default="unknown", nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    line_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_config: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_entry_point: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    parse_status: Mapped[str] = mapped_column(
        String(32), default="parsed", nullable=False
    )  # parsed | partial | unsupported | error
    parse_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("version_id", "file_path", name="uq_project_files_version_path"),
    )


class ProjectSymbol(Base, TimestampMixin):
    __tablename__ = "project_symbols"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("project_files.id", ondelete="CASCADE"), nullable=True
    )
    symbol_uid: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    qualified_name: Mapped[str] = mapped_column(String(400), nullable=False)
    symbol_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # file | module | function | class | method | api_endpoint | db_model | test_case
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    signature: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    start_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONBCompat, default=dict, nullable=False)

    __table_args__ = (
        UniqueConstraint("version_id", "symbol_uid", name="uq_project_symbols_version_uid"),
        Index("ix_project_symbols_type", "version_id", "symbol_type"),
    )


class DependencyEdge(Base, TimestampMixin):
    __tablename__ = "dependency_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_symbol_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("project_symbols.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_symbol_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("project_symbols.id", ondelete="CASCADE"), nullable=False, index=True
    )
    edge_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # IMPORTS | CALLS | INHERITS | IMPLEMENTS | USES | EXPOSES_API | ACCESSES_MODEL | TESTS
    confidence: Mapped[str] = mapped_column(
        String(24), default="confirmed", nullable=False
    )  # confirmed | probable | unresolved
    evidence: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_file: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    source_line: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONBCompat, default=dict, nullable=False)

    __table_args__ = (
        Index("ix_dependency_edges_type", "version_id", "edge_type"),
    )


class ProjectLanguage(Base, TimestampMixin):
    __tablename__ = "project_languages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    language: Mapped[str] = mapped_column(String(64), nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    line_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    percentage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    parser_support: Mapped[str] = mapped_column(
        String(32), default="full", nullable=False
    )  # full | partial | metadata_only


class DetectedFramework(Base, TimestampMixin):
    __tablename__ = "detected_frameworks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("repository_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    language: Mapped[str] = mapped_column(String(48), nullable=False)
    confidence: Mapped[str] = mapped_column(String(24), default="confirmed", nullable=False)
    evidence_file: Mapped[str] = mapped_column(String(500), nullable=False)
