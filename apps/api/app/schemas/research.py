from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Role = Literal["default", "planner", "researcher", "analyst", "verifier", "synthesizer", "judge"]
ROLES: tuple[str, ...] = ("default", "planner", "researcher", "analyst", "verifier", "synthesizer", "judge")


class ModelRef(BaseModel):
    provider_config_id: str = Field(min_length=1, max_length=36)
    model: str = Field(min_length=1, max_length=200)


class RoleRouting(ModelRef):
    fallbacks: list[ModelRef] = Field(default_factory=list, max_length=2)


class LimitOverrides(BaseModel):
    """User-adjustable limits; each is bounded so no run can be configured without safety limits."""

    max_revision_rounds: int | None = Field(default=None, ge=0, le=3)
    max_concurrent_workers: int | None = Field(default=None, ge=1, le=8)
    max_model_calls: int | None = Field(default=None, ge=10, le=300)
    max_search_requests: int | None = Field(default=None, ge=1, le=100)
    max_duration_seconds: int | None = Field(default=None, ge=60, le=3600)
    max_total_tokens: int | None = Field(default=None, ge=20_000, le=5_000_000)
    max_estimated_cost_usd: float | None = Field(default=None, ge=0.01, le=100)


class ResearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    objective: str = Field(min_length=10, max_length=2000)
    instructions: str = Field(default="", max_length=4000)
    depth: Literal["quick", "standard", "deep"] = "standard"
    source_preferences: list[str] = Field(default_factory=list, max_length=10)
    date_from: date | None = None
    date_to: date | None = None
    routing: dict[Role, RoleRouting] | None = None
    search_provider_config_id: str | None = Field(default=None, max_length=36)
    limits: LimitOverrides | None = None
    idempotency_key: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9_\-:.]+$")

    @field_validator("source_preferences")
    @classmethod
    def _prefs(cls, v: list[str]) -> list[str]:
        cleaned = [p.strip() for p in v if p.strip()]
        if any(len(p) > 100 for p in cleaned):
            raise ValueError("each source preference must be at most 100 characters")
        return cleaned

    @model_validator(mode="after")
    def _dates(self) -> ResearchRequest:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be after date_to")
        return self


class RunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    objective: str
    depth: str
    mode: str
    status: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    final_score: float | None
    revision_round: int
    error_code: str | None
    error_message: str | None


class RunDetail(RunSummary):
    instructions: str
    config: dict[str, Any]
    usage: dict[str, Any]
    limitations: list[Any]
    final_report_id: str | None
    cancel_requested: bool
    attempts: int
    plan: dict[str, Any] | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_key: str
    title: str
    description: str
    spec: dict[str, Any]
    priority: int
    origin: str
    revision_round: int
    status: str
    attempts: int
    started_at: datetime | None
    completed_at: datetime | None
    result: dict[str, Any]
    tools_used: list[Any]
    error: dict[str, Any] | None
    depends_on: list[str] = Field(default_factory=list)


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    handle: str
    url: str
    domain: str
    title: str | None
    author: str | None
    published_at: str | None
    retrieved_at: datetime
    source_type: str
    retrieval_status: str
    quality: dict[str, Any]
    is_fixture: bool


class EvidenceOut(BaseModel):
    handle: str
    source_handle: str
    task_key: str
    excerpt: str
    statement: str
    classification: str
    quote_verified: bool
    verification_status: str


class ClaimOut(BaseModel):
    handle: str
    text: str
    claim_type: str
    importance: str
    section: str | None
    status: str
    rationale: str
    uncertainty: str | None
    supporting_evidence: list[str]
    contradicting_evidence: list[str]
    supporting_sources: list[str]


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    version: int
    kind: str
    title: str
    markdown: str
    structure: dict[str, Any]
    created_at: datetime


class EvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    report_id: str
    round: int
    overall_score: float
    decision: str
    result: dict[str, Any]
    created_at: datetime


class EventOut(BaseModel):
    id: int
    type: str
    task_key: str | None
    payload: dict[str, Any]
    created_at: datetime


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
