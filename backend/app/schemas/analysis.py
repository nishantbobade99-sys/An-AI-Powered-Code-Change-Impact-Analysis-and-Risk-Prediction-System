from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class GitHubAnalyzeRequest(BaseModel):
    url: str = Field(min_length=10, max_length=500)
    project_name: Optional[str] = Field(default=None, max_length=200)
    branch: Optional[str] = Field(default=None, max_length=120)
    commit_sha: Optional[str] = Field(default=None, max_length=64)
    pr_number: Optional[int] = Field(default=None, ge=1)
    access_token: Optional[str] = Field(default=None, max_length=255)
    ignored_dirs: Optional[List[str]] = None


class GitHubValidateRequest(BaseModel):
    url: str = Field(min_length=10, max_length=500)
    access_token: Optional[str] = Field(default=None, max_length=255)


class AnalysisJobResponse(BaseModel):
    id: str
    project_id: str
    version_id: Optional[str] = None
    job_type: str
    status: str
    current_stage: str
    progress_percent: int
    stages: List[Dict[str, Any]] = Field(default_factory=list)
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime


class GraphNodeResponse(BaseModel):
    id: str
    symbol_uid: str
    label: str
    qualified_name: str
    node_type: str
    file_path: str
    language: str
    start_line: int
    end_line: int
    signature: Optional[str] = None
    in_degree: int = 0
    out_degree: int = 0
    centrality: float = 0.0
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GraphEdgeResponse(BaseModel):
    id: str
    source: str
    target: str
    edge_type: str
    confidence: str
    evidence: Optional[str] = None
    source_file: Optional[str] = None
    source_line: Optional[int] = None


class DependencyGraphResponse(BaseModel):
    project_id: str
    version_id: str
    total_nodes: int
    total_edges: int
    truncated: bool = False
    nodes: List[GraphNodeResponse]
    edges: List[GraphEdgeResponse]
    metrics: Dict[str, Any] = Field(default_factory=dict)


class ComponentDetailResponse(BaseModel):
    node: GraphNodeResponse
    incoming_dependencies: List[Dict[str, Any]]
    outgoing_dependencies: List[Dict[str, Any]]
    transitive_dependents_count: int
    transitive_dependencies_count: int
