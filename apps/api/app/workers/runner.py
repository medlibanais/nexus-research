"""Durable job runner: claims queued (or abandoned) runs with a lease and executes them.

Claiming is a compare-and-swap on ``lease_version`` that works identically on PostgreSQL and
SQLite: two workers racing for one run both read the same version, only one UPDATE matches.
A run whose lease expired (worker crashed or was killed) becomes claimable again and resumes.
Runs that exhaust ``job_max_attempts`` are failed with their partial results preserved.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import socket
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.models import ResearchEvent, ResearchRun
from app.orchestration.events import EventType
from app.orchestration.lifecycle import ACTIVE_RUN_STATUSES, RunStatus
from app.workers.executor import RunExecutor

log = get_logger("worker.runner")

# Queued runs and runs in a work phase are claimable when nobody holds a valid lease on them.
CLAIMABLE_STATUSES = [RunStatus.QUEUED.value, *(st.value for st in ACTIVE_RUN_STATUSES)]


def _lease_free(now: datetime) -> ColumnElement[bool]:
    return or_(ResearchRun.lease_expires_at.is_(None), ResearchRun.lease_expires_at < now)


def make_worker_id() -> str:
    return f"{socket.gethostname()[:40]}-{os.getpid()}-{uuid.uuid4().hex[:6]}"


class JobRunner:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        executor: RunExecutor,
        worker_id: str | None = None,
    ) -> None:
        self._factory = factory
        self._settings = settings
        self._executor = executor
        self.worker_id = worker_id or make_worker_id()
        self._active: dict[str, asyncio.Task[str | None]] = {}
        self._stop = asyncio.Event()

    async def claim_one(self) -> tuple[str, int] | None:
        now = datetime.now(UTC)
        async with self._factory() as s:
            candidates = (
                await s.execute(
                    select(
                        ResearchRun.id, ResearchRun.lease_version, ResearchRun.attempts, ResearchRun.status
                    )
                    .where(ResearchRun.status.in_(CLAIMABLE_STATUSES), _lease_free(now))
                    .where(
                        ResearchRun.id.not_in(list(self._active))
                        if self._active
                        else ResearchRun.id.is_not(None)
                    )
                    .order_by(ResearchRun.created_at)
                    .limit(5)
                )
            ).all()
        for run_id, version, attempts, status in candidates:
            if attempts >= self._settings.job_max_attempts:
                await self._give_up(run_id, version)
                continue
            async with self._factory() as s, s.begin():
                result = await s.execute(
                    update(ResearchRun)
                    .where(
                        ResearchRun.id == run_id,
                        ResearchRun.lease_version == version,
                        ResearchRun.status.in_(CLAIMABLE_STATUSES),
                        _lease_free(now),
                    )
                    .values(
                        lease_owner=self.worker_id,
                        lease_version=version + 1,
                        attempts=attempts + 1,
                        lease_expires_at=now + timedelta(seconds=self._settings.job_lease_seconds),
                        heartbeat_at=now,
                        started_at=ResearchRun.started_at if status != RunStatus.QUEUED.value else now,
                    )
                )
                if result.rowcount == 1:  # type: ignore[attr-defined]
                    log.info("run_claimed", run_id=run_id, attempt=attempts + 1, worker=self.worker_id)
                    return run_id, version + 1
        return None

    async def _give_up(self, run_id: str, version: int) -> None:
        """Fail a run that was interrupted too many times (fenced so only one worker does this)."""
        now = datetime.now(UTC)
        async with self._factory() as s, s.begin():
            result = await s.execute(
                update(ResearchRun)
                .where(ResearchRun.id == run_id, ResearchRun.lease_version == version)
                .values(
                    status=RunStatus.FAILED.value,
                    error_code="worker_interrupted",
                    lease_version=version + 1,
                    error_message="The run was interrupted repeatedly and was stopped. Partial results were preserved.",
                    completed_at=now,
                    lease_owner=None,
                    lease_expires_at=None,
                )
            )
            if result.rowcount == 1:  # type: ignore[attr-defined]
                last = (
                    await s.execute(
                        select(ResearchEvent.seq)
                        .where(ResearchEvent.run_id == run_id)
                        .order_by(ResearchEvent.seq.desc())
                        .limit(1)
                    )
                ).scalar()
                s.add(
                    ResearchEvent(
                        run_id=run_id,
                        seq=int(last or 0) + 1,
                        type=EventType.RUN_FAILED.value,
                        payload={"code": "worker_interrupted", "message": "Run interrupted too many times."},
                        created_at=now,
                    )
                )

    async def run_once(self) -> bool:
        """Claim and fully execute at most one run (used by tests and the benchmark)."""
        claimed = await self.claim_one()
        if claimed is None:
            return False
        await self._executor.execute(*claimed)
        return True

    async def run_forever(self) -> None:
        log.info(
            "worker_started",
            worker=self.worker_id,
            max_concurrent_runs=self._settings.worker_max_concurrent_runs,
        )
        while not self._stop.is_set():
            for run_id in [r for r, t in self._active.items() if t.done()]:
                self._active.pop(run_id)
            claimed = None
            if len(self._active) < self._settings.worker_max_concurrent_runs:
                try:
                    claimed = await self.claim_one()
                except Exception as exc:  # database outage: keep the loop alive and retry later
                    log.warning("claim_failed", error_type=type(exc).__name__)
            if claimed is not None:
                run_id, version = claimed
                self._active[run_id] = asyncio.create_task(self._executor.execute(run_id, version))
                continue
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=self._settings.worker_poll_interval_seconds)

    async def shutdown(self, grace_seconds: float = 20.0) -> None:
        """Stop claiming, give active runs a grace period, then release their leases for recovery."""
        self._stop.set()
        if not self._active:
            return
        _done, pending = await asyncio.wait(self._active.values(), timeout=grace_seconds)
        for task in pending:
            task.cancel()
        run_ids = [r for r, t in self._active.items() if t in pending]
        if run_ids:
            async with self._factory() as s, s.begin():
                await s.execute(
                    update(ResearchRun)
                    .where(ResearchRun.id.in_(run_ids), ResearchRun.lease_owner == self.worker_id)
                    .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
                )
            log.info("leases_released", runs=run_ids)
