"""Persistence for an executing research run (used by the orchestrator and worker).

Each method uses its own short transaction so parallel research tasks never share a session.
Run-level writes are fenced by ``lease_version``: if another worker has re-claimed the run, the
update affects zero rows and :class:`LeaseLost` aborts this (stale) execution.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import (
    Claim,
    ClaimEvidence,
    Evaluation,
    EvidenceItem,
    Report,
    ResearchEvent,
    ResearchPlan,
    ResearchRun,
    ResearchTask,
    Source,
    TaskDependency,
    UsageRecord,
)
from app.orchestration.lifecycle import check_run_transition, check_task_transition
from app.providers.client import CallRecord


class LeaseLost(Exception):
    """This worker no longer owns the run (lease expired and the run was re-claimed)."""


def _now() -> datetime:
    return datetime.now(UTC)


class RunRepository:
    def __init__(self, factory: async_sessionmaker[AsyncSession], run_id: str, lease_version: int) -> None:
        self._factory = factory
        self.run_id = run_id
        self.lease_version = lease_version

    # ------------------------------------------------------------------ run
    async def load_run(self) -> ResearchRun:
        async with self._factory() as s:
            run = await s.get(ResearchRun, self.run_id)
            if run is None:
                raise LeaseLost("run no longer exists")
            return run

    async def _fenced_update(self, s: AsyncSession, **values: Any) -> None:
        result = await s.execute(
            update(ResearchRun)
            .where(ResearchRun.id == self.run_id, ResearchRun.lease_version == self.lease_version)
            .values(**values)
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise LeaseLost(f"lease for run {self.run_id} was lost")

    async def set_status(self, status: str, **extra: Any) -> None:
        async with self._factory() as s, s.begin():
            current = (
                await s.execute(select(ResearchRun.status).where(ResearchRun.id == self.run_id))
            ).scalar_one()
            check_run_transition(current, status)
            await self._fenced_update(s, status=status, **extra)

    async def update_run(self, **values: Any) -> None:
        async with self._factory() as s, s.begin():
            await self._fenced_update(s, **values)

    async def heartbeat(self, lease_seconds: int) -> bool:
        """Extend the lease; returns the run's cancel_requested flag."""
        from datetime import timedelta

        async with self._factory() as s, s.begin():
            now = _now()
            await self._fenced_update(
                s, heartbeat_at=now, lease_expires_at=now + timedelta(seconds=lease_seconds)
            )
            return bool(
                (
                    await s.execute(select(ResearchRun.cancel_requested).where(ResearchRun.id == self.run_id))
                ).scalar_one()
            )

    async def cancel_requested(self) -> bool:
        async with self._factory() as s:
            return bool(
                (
                    await s.execute(select(ResearchRun.cancel_requested).where(ResearchRun.id == self.run_id))
                ).scalar_one()
            )

    # ------------------------------------------------------------------ plan & tasks
    async def load_plan(self) -> dict[str, Any] | None:
        async with self._factory() as s:
            row = (
                await s.execute(select(ResearchPlan).where(ResearchPlan.run_id == self.run_id))
            ).scalar_one_or_none()
            return dict(row.plan) if row else None

    async def save_plan(self, plan: dict[str, Any]) -> None:
        async with self._factory() as s, s.begin():
            row = (
                await s.execute(select(ResearchPlan).where(ResearchPlan.run_id == self.run_id))
            ).scalar_one_or_none()
            if row is None:
                s.add(ResearchPlan(run_id=self.run_id, plan=plan))
            else:
                row.plan = plan

    async def create_tasks(self, tasks: list[dict[str, Any]], *, origin: str, revision_round: int) -> None:
        """Insert tasks and dependency edges idempotently (existing task keys are left untouched)."""
        async with self._factory() as s, s.begin():
            existing = {
                k: i
                for k, i in (
                    await s.execute(
                        select(ResearchTask.task_key, ResearchTask.id).where(
                            ResearchTask.run_id == self.run_id
                        )
                    )
                ).all()
            }
            new_rows: dict[str, ResearchTask] = {}
            for t in tasks:
                if t["id"] in existing:
                    continue
                row = ResearchTask(
                    run_id=self.run_id,
                    task_key=t["id"],
                    title=t["title"],
                    description=t.get("description", ""),
                    spec=t,
                    priority=t.get("priority", 2),
                    origin=origin,
                    revision_round=revision_round,
                )
                s.add(row)
                new_rows[t["id"]] = row
            await s.flush()
            ids = {**existing, **{k: r.id for k, r in new_rows.items()}}
            for t in tasks:
                if t["id"] not in new_rows:
                    continue
                for dep in t.get("depends_on", []):
                    if dep in ids:
                        s.add(TaskDependency(task_id=ids[t["id"]], depends_on_id=ids[dep]))

    async def load_tasks(self) -> list[ResearchTask]:
        async with self._factory() as s:
            return list(
                (
                    await s.execute(
                        select(ResearchTask)
                        .where(ResearchTask.run_id == self.run_id)
                        .order_by(ResearchTask.created_at)
                    )
                ).scalars()
            )

    async def update_task(self, task_key: str, *, status: str | None = None, **values: Any) -> None:
        async with self._factory() as s, s.begin():
            task = (
                await s.execute(
                    select(ResearchTask).where(
                        ResearchTask.run_id == self.run_id, ResearchTask.task_key == task_key
                    )
                )
            ).scalar_one()
            if status is not None and status != task.status:
                check_task_transition(task.status, status)
                task.status = status
            for key, value in values.items():
                setattr(task, key, value)

    async def reset_interrupted_tasks(self) -> list[str]:
        """Tasks left RUNNING by a crashed worker go back to PENDING (their partial output is discarded)."""
        async with self._factory() as s, s.begin():
            rows = list(
                (
                    await s.execute(
                        select(ResearchTask).where(
                            ResearchTask.run_id == self.run_id, ResearchTask.status == "running"
                        )
                    )
                ).scalars()
            )
            for row in rows:
                row.status = "pending"
            return [r.task_key for r in rows]

    # ------------------------------------------------------------------ evidence
    async def insert_source(self, values: dict[str, Any]) -> str:
        async with self._factory() as s, s.begin():
            row = Source(run_id=self.run_id, **values)
            s.add(row)
            await s.flush()
            return row.id

    async def insert_evidence(self, values: dict[str, Any]) -> str:
        async with self._factory() as s, s.begin():
            row = EvidenceItem(run_id=self.run_id, **values)
            s.add(row)
            await s.flush()
            return row.id

    async def load_sources(self) -> list[Source]:
        async with self._factory() as s:
            return list((await s.execute(select(Source).where(Source.run_id == self.run_id))).scalars())

    async def load_evidence(self) -> list[EvidenceItem]:
        async with self._factory() as s:
            return list(
                (await s.execute(select(EvidenceItem).where(EvidenceItem.run_id == self.run_id))).scalars()
            )

    async def update_evidence_status(self, statuses: dict[str, str]) -> None:
        async with self._factory() as s, s.begin():
            for handle, status in statuses.items():
                await s.execute(
                    update(EvidenceItem)
                    .where(EvidenceItem.run_id == self.run_id, EvidenceItem.handle == handle)
                    .values(verification_status=status)
                )

    async def replace_claims(self, claims: list[dict[str, Any]], evidence_ids: dict[str, str]) -> None:
        async with self._factory() as s, s.begin():
            await s.execute(delete(Claim).where(Claim.run_id == self.run_id))
            for c in claims:
                row = Claim(
                    run_id=self.run_id,
                    handle=c["handle"],
                    text=c["text"],
                    claim_type=c["claim_type"],
                    importance=c["importance"],
                    section=c.get("section"),
                    status=c["status"],
                    rationale=c.get("rationale", ""),
                    uncertainty=c.get("uncertainty"),
                    verification=c.get("verification", {}),
                )
                s.add(row)
                await s.flush()
                links = {(e, "supports") for e in c.get("evidence", [])} | {
                    (e, "contradicts") for e in c.get("contradicting_evidence", [])
                }
                for handle, relation in sorted(links):
                    if handle in evidence_ids:
                        s.add(
                            ClaimEvidence(
                                claim_id=row.id, evidence_id=evidence_ids[handle], relation=relation
                            )
                        )

    # ------------------------------------------------------------------ reports & evaluations
    async def next_report_version(self) -> int:
        async with self._factory() as s:
            current = (
                await s.execute(select(func.max(Report.version)).where(Report.run_id == self.run_id))
            ).scalar()
            return int(current or 0) + 1

    async def save_report(
        self, *, kind: str, title: str, markdown: str, structure: dict[str, Any]
    ) -> tuple[str, int]:
        version = await self.next_report_version()
        async with self._factory() as s, s.begin():
            row = Report(
                run_id=self.run_id,
                version=version,
                kind=kind,
                title=title,
                markdown=markdown,
                structure=structure,
            )
            s.add(row)
            await s.flush()
            return row.id, version

    async def set_report_kind(self, report_id: str, kind: str) -> None:
        async with self._factory() as s, s.begin():
            await s.execute(update(Report).where(Report.id == report_id).values(kind=kind))

    async def save_evaluation(
        self, *, report_id: str, round_: int, overall: float, decision: str, result: dict[str, Any]
    ) -> str:
        async with self._factory() as s, s.begin():
            row = Evaluation(
                run_id=self.run_id,
                report_id=report_id,
                round=round_,
                overall_score=overall,
                decision=decision,
                result=result,
            )
            s.add(row)
            await s.flush()
            return row.id

    async def add_usage(self, record: CallRecord) -> None:
        async with self._factory() as s, s.begin():
            s.add(
                UsageRecord(
                    run_id=self.run_id,
                    role=record.role,
                    provider_kind=record.provider_kind,
                    model=record.model,
                    input_tokens=record.input_tokens,
                    output_tokens=record.output_tokens,
                    latency_ms=record.latency_ms,
                    cost_estimate_usd=record.cost_estimate_usd,
                    success=record.success,
                )
            )

    # ------------------------------------------------------------------ events
    async def max_event_seq(self) -> int:
        async with self._factory() as s:
            return int(
                (
                    await s.execute(
                        select(func.max(ResearchEvent.seq)).where(ResearchEvent.run_id == self.run_id)
                    )
                ).scalar()
                or 0
            )

    async def append_event(
        self, seq: int, type_: str, task_key: str | None, payload: dict[str, Any], at: datetime
    ) -> None:
        async with self._factory() as s, s.begin():
            s.add(
                ResearchEvent(
                    run_id=self.run_id, seq=seq, type=type_, task_key=task_key, payload=payload, created_at=at
                )
            )
