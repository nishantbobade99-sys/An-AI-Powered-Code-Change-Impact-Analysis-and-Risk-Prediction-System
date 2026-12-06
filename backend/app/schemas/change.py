from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class CompareRequest(BaseModel):
    project_id: str
    compare_mode: str = Field(
        pattern="^(github_commits|github_branches|github_pr|zip_snapshots|manual_files|unified_diff)$"
    )
    title: Optional[str] = Field(default=None, max_length=250)
    base_version_id: Optional[str] = None
    head_version_id: Optional[str] = None
    base_ref: Optional[str] = Field(default=None, max_length=150)
    head_ref: Optional[str] = Field(default=None, max_length=150)
    pr_number: Optional[int] = Field(default=None, ge=1)
    manual_files: Optional[List[str]] = None
    unified_diff: Optional[str] = Field(default=None, max_length=500000)


class RiskThresholdConfig(BaseModel):
    medium: int = Field(default=30, ge=1, le=98)
    high: int = Field(default=60, ge=2, le=99)
    critical: int = Field(default=80, ge=3, le=100)


class ChangedSymbolResponse(BaseModel):
    id: str
    file_path: str
    symbol_uid: str
    symbol_name: str
    symbol_type: str
    change_type: str
    lines_added: int
    lines_deleted: int
    before_signature: Optional[str] = None
    after_signature: Optional[str] = None


class ImpactedComponentResponse(BaseModel):
    id: str
    symbol_uid: str
    component_name: str
    file_path: str
    component_type: str
    impact_level: str
    impact_category: str
    distance: int
    direction: str
    relationship_type: str
    dependency_path: List[str]
    criticality: str
    confidence: str
    evidence: str
    explanation: str


class RiskFactorResponse(BaseModel):
    factor_key: str
    factor_name: str
    raw_value: float
    normalized_score: float
    weight: float
    weighted_contribution: float
    basis: str
    explanation: str


class RiskAssessmentResponse(BaseModel):
    id: str
    overall_score: float
    risk_category: str
    thresholds: Dict[str, int]
    weights: Dict[str, float]
    summary: str
    recommended_actions: List[str]
    model_type: str
    facts_vs_heuristics: Dict[str, Any]
    factors: List[RiskFactorResponse]


class TestRecommendationResponse(BaseModel):
    id: str
    test_file_path: str
    test_name: str
    framework: str
    priority: str
    rank_score: float
    mapping_type: str
    reason: str
    related_components: List[str]
    expected_purpose: str
    is_ai_suggested: bool
    suggested_scenario: Optional[Dict[str, Any]] = None


class ChangeAnalysisDetailResponse(BaseModel):
    id: str
    project_id: str
    compare_mode: str
    title: str
    base_ref: Optional[str] = None
    head_ref: Optional[str] = None
    base_version_id: Optional[str] = None
    head_version_id: Optional[str] = None
    summary: Dict[str, Any]
    changed_files: List[Dict[str, Any]]
    changed_symbols: List[ChangedSymbolResponse]
    impacted_components: List[ImpactedComponentResponse]
    risk_assessment: Optional[RiskAssessmentResponse] = None
    test_recommendations: List[TestRecommendationResponse] = Field(default_factory=list)
    coverage_gaps: List[Dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
