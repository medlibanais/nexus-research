"""Durability tests: crash recovery, lease fencing, duplicate delivery, retry exhaustion."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.models import ResearchEvent, ResearchRun, ResearchTask
from app.repositories.research import LeaseLost, RunRepository
from app.schemas.research import ResearchRequest
from tests.conftest import DemoUser, RunnerFactory


async def _expire_lease(factory, run_id: str) -> None:  # type: ignore[no-untyped-def]
    async with factory() as s, s.begin():
        await s.execute(
            update(ResearchRun)
            .where(ResearchRun.id == run_id)
            .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=5))
        )


async def test_crashed_worker_run_is_recovered_and_reuses_completed_tasks(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="deep")
    )
    crashing = make_runner(latency=0.25, worker_id="worker-a")
    claimed = await crashing.claim_one()
    assert claimed is not None
    execution = asyncio.create_task(crashing._executor.execute(*claimed))
    # Wait until at least one task has completed, then "kill" the worker mid-run.
    for _ in range(200):
        await asyncio.sleep(0.05)
        async with factory() as s:
            done = (
                (
                    await s.execute(
                        select(ResearchTask).where(
                            ResearchTask.run_id == run.id, ResearchTask.status == "completed"
                        )
                    )
                )
                .scalars()
                .all()
            )
        if done:
            break
    assert done, "a task should complete before the simulated crash"
    execution.cancel()
    with pytest.raises(asyncio.CancelledError):
        await execution
    completed_before = {t.task_key: t.completed_at for t in done}

    async with factory() as s:
        interrupted = await s.get(ResearchRun, run.id)
    assert interrupted is not None and interrupted.status == "researching"

    # Another worker cannot claim while the lease is valid...
    rescuer = make_runner(worker_id="worker-b")
    assert await rescuer.claim_one() is None
    # ...but takes over once it expires, and resumes from persisted progress.
    await _expire_lease(factory, run.id)
    assert await rescuer.run_once()
    async with factory() as s:
        final = await s.get(ResearchRun, run.id)
        events = [
            e.type
            for e in (
                await s.execute(
                    select(ResearchEvent).where(ResearchEvent.run_id == run.id).order_by(ResearchEvent.seq)
                )
            ).scalars()
        ]
        tasks = {
            t.task_key: t
            for t in (await s.execute(select(ResearchTask).where(ResearchTask.run_id == run.id))).scalars()
        }
    assert final is not None and final.status in {"completed", "completed_with_limitations"}
    assert final.attempts == 2
    assert "run.resumed" in events
    for key, completed_at in completed_before.items():
        assert tasks[key].completed_at == completed_at, f"completed task {key} must not be re-executed"
        assert tasks[key].attempts == 1


async def test_stale_worker_writes_are_fenced(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="quick")
    )
    runner = make_runner()
    claimed = await runner.claim_one()
    assert claimed is not None
    run_id, version = claimed
    await _expire_lease(factory, run_id)
    second = await make_runner().claim_one()
    assert second is not None and second[1] == version + 1
    stale = RunRepository(factory, run_id, version)
    with pytest.raises(LeaseLost):
        await stale.update_run(revision_round=9)
    with pytest.raises(LeaseLost):
        await stale.heartbeat(30)


async def test_duplicate_delivery_only_one_worker_claims(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="quick")
    )
    runners = [make_runner(worker_id=f"w{i}") for i in range(5)]
    results = await asyncio.gather(*(r.claim_one() for r in runners))
    assert sum(1 for r in results if r is not None) == 1


async def test_run_interrupted_too_often_is_failed_with_partials(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory, settings
) -> None:  # type: ignore[no-untyped-def]
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="quick")
    )
    async with factory() as s, s.begin():
        await s.execute(
            update(ResearchRun)
            .where(ResearchRun.id == run.id)
            .values(
                status="researching",
                attempts=settings.job_max_attempts,
                lease_version=3,
                lease_expires_at=datetime.now(UTC) - timedelta(seconds=1),
            )
        )
    assert await make_runner().claim_one() is None
    async with factory() as s:
        final = await s.get(ResearchRun, run.id)
    assert final is not None and final.status == "failed" and final.error_code == "worker_interrupted"


async def test_idempotent_run_creation(research, demo_user: DemoUser) -> None:
    req = ResearchRequest(objective="Investigate vector databases", depth="quick", idempotency_key="abc-123")
    first = await research.create_run(demo_user.id, req)
    second = await research.create_run(demo_user.id, req)
    assert first.id == second.id


async def test_graceful_shutdown_releases_lease(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="deep")
    )
    runner = make_runner(latency=0.5)
    loop_task = asyncio.create_task(runner.run_forever())
    for _ in range(100):
        await asyncio.sleep(0.05)
        async with factory() as s:
            current = await s.get(ResearchRun, run.id)
        if current is not None and current.status == "researching":
            break
    await runner.shutdown(grace_seconds=0.1)
    loop_task.cancel()
    async with factory() as s:
        released = await s.get(ResearchRun, run.id)
    assert released is not None
    assert released.lease_expires_at is not None and released.lease_expires_at <= datetime.now(UTC)
    # A new worker picks it up immediately and finishes it.
    assert await make_runner().run_once()
    async with factory() as s:
        final = await s.get(ResearchRun, run.id)
    assert final is not None and final.status in {"completed", "completed_with_limitations"}
