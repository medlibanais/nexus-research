"""Research run persistence: runs (which double as durable jobs), plans, tasks, events,
sources, evidence, claims, reports, evaluations and usage records."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin

# SQLite only auto-increments INTEGER PRIMARY KEY; PostgreSQL gets a BIGINT identity.
BigIntPK = BigInteger().with_variant(Integer(), "sqlite")


class ResearchRun(IdMixin, TimestampMixin, Base):
    __tablename__ = "research_runs"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_research_runs_user_idempotency"),
        Index("ix_research_runs_user_created", "user_id", "created_at"),
        Index("ix_research_runs_claimable", "status", "lease_expires_at"),
    )

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    objective: Mapped[str] = mapped_column(Text)
    instructions: Mapped[str] = mapped_column(Text, default="")
    depth: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(8))  # "live" | "demo" (mock provider + fixtures)
    status: Mapped[str] = mapped_column(String(32), default="queued")
    # Snapshot of limits, routing (provider config ids + model names only), preferences.
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), nullable=True)

    # --- job management ---
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    lease_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # Incremented on every claim; used as a fencing token so a stale worker cannot write.
    lease_version: Mapped[int] = mapped_column(Integer, default=0)

    # --- outcome ---
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    limitations: Mapped[list[Any]] = mapped_column(default=list)
    usage: Mapped[dict[str, Any]] = mapped_column(default=dict)
    revision_round: Mapped[int] = mapped_column(Integer, default=0)
    final_report_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    final_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResearchPlan(IdMixin, TimestampMixin, Base):
    __tablename__ = "research_plans"

    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"), unique=True)
    plan: Mapped[dict[str, Any]] = mapped_column()


class ResearchTask(IdMixin, TimestampMixin, Base):
    __tablename__ = "research_tasks"
    __table_args__ = (UniqueConstraint("run_id", "task_key", name="uq_research_tasks_run_key"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"), index=True)
    task_key: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    spec: Mapped[dict[str, Any]] = mapped_column(default=dict)  # questions, evidence reqs, tools, ...
    priority: Mapped[int] = mapped_column(Integer, default=2)
    origin: Mapped[str] = mapped_column(String(16), default="plan")  # plan | revision
    revision_round: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result: Mapped[dict[str, Any]] = mapped_column(default=dict)  # structured findings
    tools_used: Mapped[list[Any]] = mapped_column(default=list)
    usage: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[dict[str, Any] | None] = mapped_column(nullable=True)


class TaskDependency(Base):
    __tablename__ = "task_dependencies"

    task_id: Mapped[str] = mapped_column(ForeignKey("research_tasks.id", ondelete="CASCADE"), primary_key=True)
    depends_on_id: Mapped[str] = mapped_column(
        ForeignKey("research_tasks.id", ondelete="CASCADE"), primary_key=True
    )


class ResearchEvent(Base):
    """Append-only execution event log; ``seq`` is the per-run SSE event id used for replay."""

    __tablename__ = "research_events"
    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_research_events_run_seq"),)

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(48))
    task_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Source(IdMixin, Base):
    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("run_id", "canonical_url", name="uq_sources_run_url"),
        UniqueConstraint("run_id", "handle", name="uq_sources_run_handle"),
    )

    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"), index=True)
    handle: Mapped[str] = mapped_column(String(16))  # "S1" — the citation id used in reports
    url: Mapped[str] = mapped_column(String(2000))
    canonical_url: Mapped[str] = mapped_column(String(2000))
    domain: Mapped[str] = mapped_column(String(255))
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    author: Mapped[str | None] = mapped_column(String(300), nullable=True)
    published_at: Mapped[str | None] = mapped_column(String(32), nullable=True)  # ISO date or None
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_type: Mapped[str] = mapped_column(String(32), default="unknown")
    fingerprint: Mapped[str] = mapped_column(String(64))
    excerpt: Mapped[str] = mapped_column(Text, default="")  # bounded relevant text, not full doc
    retrieval_status: Mapped[str] = mapped_column(String(24))
    quality: Mapped[dict[str, Any]] = mapped_column(default=dict)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class EvidenceItem(IdMixin, Base):
    __tablename__ = "evidence_items"
    __table_args__ = (UniqueConstraint("run_id", "handle", name="uq_evidence_run_handle"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"), index=True)
    handle: Mapped[str] = mapped_column(String(16))  # "E1"
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    task_key: Mapped[str] = mapped_column(String(32))
    excerpt: Mapped[str] = mapped_column(Text)
    statement: Mapped[str] = mapped_column(Text)
    classification: Mapped[str] = mapped_column(String(24))  # fact|statistic|opinion|estimate|...
    quote_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified")
    extracted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Claim(IdMixin, Base):
    __tablename__ = "claims"
    __table_args__ = (UniqueConstraint("run_id", "handle", name="uq_claims_run_handle"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"), index=True)
    handle: Mapped[str] = mapped_column(String(16))  # "C1"
    text: Mapped[str] = mapped_column(Text)
    claim_type: Mapped[str] = mapped_column(String(24))  # fact|inference|estimate|opinion|recommendation
    importance: Mapped[str] = mapped_column(String(16), default="normal")  # critical|normal
    section: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="unverified")
    rationale: Mapped[str] = mapped_column(Text, default="")
    uncertainty: Mapped[str | None] = mapped_column(String(200), nullable=True)
    verification: Mapped[dict[str, Any]] = mapped_column(default=dict)


class ClaimEvidence(Base):
    __tablename__ = "claim_evidence"

    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(
        ForeignKey("evidence_items.id", ondelete="CASCADE"), primary_key=True
    )
    relation: Mapped[str] = mapped_column(String(16))  # supports | contradicts


class Report(IdMixin, TimestampMixin, Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("run_id", "version", name="uq_reports_run_version"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16))  # draft | final | partial
    title: Mapped[str] = mapped_column(String(300))
    markdown: Mapped[str] = mapped_column(Text)
    structure: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Evaluation(IdMixin, TimestampMixin, Base):
    __tablename__ = "evaluations"

    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"), index=True)
    report_id: Mapped[str] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"))
    round: Mapped[int] = mapped_column(Integer)
    overall_score: Mapped[float] = mapped_column(Float)
    decision: Mapped[str] = mapped_column(String(16))  # pass | revise | fail
    result: Mapped[dict[str, Any]] = mapped_column(default=dict)


class UsageRecord(IdMixin, TimestampMixin, Base):
    __tablename__ = "usage_records"

    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(32))
    provider_kind: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(200))
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer)
    cost_estimate_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean)
