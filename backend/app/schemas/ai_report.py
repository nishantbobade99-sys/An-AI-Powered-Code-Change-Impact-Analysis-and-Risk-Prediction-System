from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class AIExplainRequest(BaseModel):
    project_id: str
    change_id: Optional[str] = None
    query_type: str = Field(
        default="architecture",
        pattern="^(architecture|impact|risk|regression|test_suggestion|dependency)$",
    )
    target_symbol_uid: Optional[str] = None


class AIChatRequest(BaseModel):
    project_id: str
    change_id: Optional[str] = None
    question: str = Field(min_length=2, max_length=2000)


class AIExplanationResponse(BaseModel):
    id: str
    project_id: str
    change_id: Optional[str] = None
    query_type: str
    prompt_summary: str
    response_text: str
    citations: List[Dict[str, Any]] = Field(default_factory=list)
    provider: str
    model: str
    status: str
    created_at: datetime


class TestExecuteRequest(BaseModel):
    change_id: str
    recommendation_ids: Optional[List[str]] = None


class ReportResponse(BaseModel):
    id: str
    project_id: str
    version_id: Optional[str] = None
    change_id: Optional[str] = None
    title: str
    report_type: str
    report_data: Dict[str, Any]
    limitations: List[str]
    created_at: datetime
