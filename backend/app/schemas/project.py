from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    source_type: str = Field(pattern="^(github|zip)$")
    ignored_dirs: Optional[List[str]] = None


class ProjectResponse(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    source_type: str
    default_branch: Optional[str] = None
    ignored_dirs: List[str] = Field(default_factory=list)
    latest_version_id: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: datetime


class ProjectVersionResponse(BaseModel):
    id: str
    project_id: str
    version_label: str
    source_kind: str
    commit_sha: Optional[str] = None
    branch_name: Optional[str] = None
    pr_number: Optional[int] = None
    base_commit_sha: Optional[str] = None
    upload_status: str
    file_count: int
    analyzed_file_count: int
    skipped_file_count: int
    total_size_bytes: int
    summary: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class LanguageStatResponse(BaseModel):
    language: str
    file_count: int
    line_count: int
    percentage: float
    parser_support: str


class FrameworkStatResponse(BaseModel):
    name: str
    category: str
    language: str
    confidence: str
    evidence_file: str


class ProjectFileResponse(BaseModel):
    id: str
    file_path: str
    language: str
    size_bytes: int
    line_count: int
    is_test: bool
    is_config: bool
    is_entry_point: bool
    parse_status: str
    parse_error: Optional[str] = None


class ProjectSymbolResponse(BaseModel):
    id: str
    symbol_uid: str
    name: str
    qualified_name: str
    symbol_type: str
    file_path: str
    signature: Optional[str] = None
    start_line: int
    end_line: int
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ProjectOverviewResponse(BaseModel):
    project: ProjectResponse
    repository: Optional[Dict[str, Any]] = None
    latest_version: Optional[ProjectVersionResponse] = None
    versions: List[ProjectVersionResponse] = Field(default_factory=list)
    languages: List[LanguageStatResponse] = Field(default_factory=list)
    frameworks: List[FrameworkStatResponse] = Field(default_factory=list)
    inventory: Dict[str, Any] = Field(default_factory=dict)
    directory_tree: List[Dict[str, Any]] = Field(default_factory=list)
    api_endpoints: List[ProjectSymbolResponse] = Field(default_factory=list)
    db_models: List[ProjectSymbolResponse] = Field(default_factory=list)
    test_summary: Dict[str, Any] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)


class DashboardMetricsResponse(BaseModel):
    total_projects: int
    projects_analyzed: int
    files_analyzed: int
    dependencies_discovered: int
    total_change_analyses: int
    high_risk_changes: int
    test_recommendations: int
    risk_distribution: List[Dict[str, Any]]
    language_distribution: List[Dict[str, Any]]
    recent_projects: List[ProjectResponse]
    recent_changes: List[Dict[str, Any]]
    recent_activity: List[Dict[str, Any]]
