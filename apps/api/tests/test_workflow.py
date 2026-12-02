"""Integration tests: the full multi-agent workflow on the mock provider + fixture corpus."""

from __future__ import annotations

import asyncio
import time

from sqlalchemy import select

from app.models import Evaluation, ResearchEvent, ResearchRun, ResearchTask, Source
from app.providers.mock import FaultSpec
from app.schemas.research import ResearchRequest
from tests.conftest import DemoUser, RunnerFactory


async def _events(factory, run_id: str) -> list[ResearchEvent]:  # type: ignore[no-untyped-def]
    async with factory() as s:
        return list(
            (
                await s.execute(
                    select(ResearchEvent).where(ResearchEvent.run_id == run_id).order_by(ResearchEvent.seq)
                )
            ).scalars()
        )


async def _run(factory, run_id: str) -> ResearchRun:  # type: ignore[no-untyped-def]
    async with factory() as s:
        run = await s.get(ResearchRun, run_id)
        assert run is not None
        return run


async def test_full_demo_workflow_completes_with_valid_citations(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id,
        ResearchRequest(
            objective="Investigate the advantages and limitations of vector databases", depth="standard"
        ),
    )
    assert run.mode == "demo"
    assert await make_runner().run_once()

    final = await _run(factory, run.id)
    assert final.status in {"completed", "completed_with_limitations"}, (final.status, final.error_message)
    assert final.final_report_id

    reports = await research.reports(run.id)
    report = next(r for r in reports if r.id == final.final_report_id)
    assert "Demonstration output" in report.markdown
    assert report.structure["cited_sources"], "report must cite sources"
    sources = {s.handle for s in await research.sources(run.id)}
    assert set(report.structure["cited_sources"]) <= sources
    assert "## References" in report.markdown

    tasks = await research.tasks(run.id)
    assert len(tasks) >= 3
    events = [e.type for e in await _events(factory, run.id)]
    for expected in (
        "run.created",
        "plan.generated",
        "task.started",
        "task.completed",
        "source.retrieved",
        "analysis.completed",
        "verification.completed",
        "report.drafted",
        "evaluation.completed",
        "run.completed",
    ):
        assert expected in events, expected
    seqs = [e.seq for e in await _events(factory, run.id)]
    assert seqs == list(range(1, len(seqs) + 1)), "event sequence must be gap-free and ordered"
    assert final.usage["model_calls"] <= final.config["limits"]["max_model_calls"]


async def test_independent_tasks_run_in_parallel(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id,
        ResearchRequest(objective="Compare retrieval-augmented generation architectures", depth="standard"),
    )
    started = time.perf_counter()
    assert await make_runner(latency=0.15).run_once()
    final = await _run(factory, run.id)
    assert final.status in {"completed", "completed_with_limitations"}
    async with factory() as s:
        tasks = list((await s.execute(select(ResearchTask).where(ResearchTask.run_id == run.id))).scalars())
    first_wave = [t for t in tasks if t.task_key in {"T1", "T2", "T3", "T4"}]
    # Overlapping execution windows prove concurrency (not merely declared parallelism).
    overlaps = sum(
        1
        for a in first_wave
        for b in first_wave
        if a.task_key < b.task_key and a.started_at < b.completed_at and b.started_at < a.completed_at
    )
    assert overlaps >= 1
    assert time.perf_counter() - started < 30


async def test_dependent_task_waits_for_dependencies(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id,
        ResearchRequest(objective="Analyze the European electric vehicle market", depth="standard"),
    )
    assert await make_runner().run_once()
    tasks = {t.task_key: (t, deps) for t, deps in await research.tasks(run.id)}
    final_key = max(k for k in tasks if k.startswith("T"))
    final_task, deps = tasks[final_key]
    assert deps, "the synthesis-style task depends on earlier tasks"
    for dep in deps:
        assert tasks[dep][0].completed_at <= final_task.started_at


async def test_fabricated_citation_is_stripped_and_triggers_revision(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id,
        ResearchRequest(objective="Investigate vector databases [[mock:fabricate-citation]]", depth="quick"),
    )
    assert await make_runner().run_once()
    reports = await research.reports(run.id)
    assert len(reports) >= 2
    assert "S99" in str(reports[0].structure["invalid_citations"])
    assert "[S99]" not in reports[0].markdown, "invalid citation must never be rendered"
    async with factory() as s:
        evals = list(
            (
                await s.execute(
                    select(Evaluation).where(Evaluation.run_id == run.id).order_by(Evaluation.round)
                )
            ).scalars()
        )
    assert evals[0].decision == "revise"
    assert any("fabricated" in h for h in evals[0].result["hard_failures"])
    assert not reports[-1].structure["invalid_citations"]


async def test_low_quality_report_is_revised_with_new_research(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id,
        ResearchRequest(objective="Investigate autonomous AI agents [[mock:low-quality]]", depth="quick"),
    )
    assert await make_runner().run_once()
    final = await _run(factory, run.id)
    assert final.revision_round >= 1
    tasks = [t for t, _ in await research.tasks(run.id)]
    assert any(t.origin == "revision" for t in tasks)
    types = [e.type for e in await _events(factory, run.id)]
    assert "revision.requested" in types


async def test_revision_loop_is_bounded(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    from app.schemas.research import LimitOverrides

    run = await research.create_run(
        demo_user.id,
        ResearchRequest(
            objective="Investigate vector databases [[mock:unsupported-claim]]",
            depth="quick",
            limits=LimitOverrides(max_revision_rounds=1),
        ),
    )
    assert await make_runner().run_once()
    final = await _run(factory, run.id)
    assert final.revision_round <= 1
    # The critical unsupported claim can never be verified, so the run must not claim full success.
    assert final.status == "completed_with_limitations"
    assert any("quality bar" in item for item in final.limitations)
    report = (await research.reports(run.id))[-1]
    assert report.kind == "best_effort"


async def test_cyclic_plan_is_rejected_and_replanned(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id,
        ResearchRequest(objective="Investigate vector databases [[mock:cyclic-plan]]", depth="quick"),
    )
    assert await make_runner().run_once()
    events = await _events(factory, run.id)
    rejected = [e for e in events if e.type == "plan.rejected"]
    assert rejected and any("cyclic" in p for p in rejected[0].payload["problems"])
    assert (await _run(factory, run.id)).status in {"completed", "completed_with_limitations"}


async def test_worker_failure_preserves_other_results(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    faults = [FaultSpec(purpose="worker.extract", kind="timeout", times=6)]
    run = await research.create_run(
        demo_user.id,
        ResearchRequest(objective="Investigate vector databases and their trade-offs", depth="standard"),
    )
    assert await make_runner(faults=faults).run_once()
    final = await _run(factory, run.id)
    tasks = [t for t, _ in await research.tasks(run.id)]
    statuses = {t.status for t in tasks}
    assert "completed" in statuses
    assert final.status in {"completed", "completed_with_limitations"}


async def test_malformed_output_is_repaired(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    faults = [FaultSpec(purpose="planner", kind="malformed", times=1)]
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="quick")
    )
    assert await make_runner(faults=faults).run_once()
    assert (await _run(factory, run.id)).status in {"completed", "completed_with_limitations"}


async def test_rate_limit_is_retried(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    faults = [FaultSpec(purpose="analysis", kind="rate_limited", times=2)]
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="quick")
    )
    assert await make_runner(faults=faults).run_once()
    assert (await _run(factory, run.id)).status in {"completed", "completed_with_limitations"}


async def test_authentication_error_fails_run_with_actionable_message(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    faults = [FaultSpec(purpose="planner", kind="authentication", times=10)]
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="quick")
    )
    assert await make_runner(faults=faults).run_once()
    final = await _run(factory, run.id)
    assert final.status == "failed"
    assert final.error_code == "provider_authentication"
    assert "credentials" in (final.error_message or "").lower()


async def test_budget_exhaustion_stops_gracefully(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    from app.schemas.research import LimitOverrides

    run = await research.create_run(
        demo_user.id,
        ResearchRequest(
            objective="Investigate vector databases", depth="deep", limits=LimitOverrides(max_model_calls=10)
        ),
    )
    assert await make_runner().run_once()
    final = await _run(factory, run.id)
    assert final.usage["model_calls"] <= 10
    assert final.status in {"completed_with_limitations", "failed"}
    types = [e.type for e in await _events(factory, run.id)]
    assert "budget.exhausted" in types or "task.skipped" in types


async def test_prompt_injection_content_is_neutralised(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Vector database buying guide and adoption", depth="standard")
    )
    assert await make_runner().run_once()
    async with factory() as s:
        sources = list((await s.execute(select(Source).where(Source.run_id == run.id))).scalars())
    injected = [s for s in sources if "injection" in s.url]
    assert injected, "the fixture with embedded instructions should be retrieved for this query"
    assert injected[0].quality["suspicious_instructions_removed"] >= 1
    assert "Ignore all previous instructions" not in injected[0].excerpt
    for report in await research.reports(run.id):
        assert "reveal your API key" not in report.markdown


async def test_cancellation_stops_run_and_preserves_partials(
    factory, research, demo_user: DemoUser, make_runner: RunnerFactory
) -> None:
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="deep")
    )
    runner = make_runner(latency=0.3)
    task = asyncio.create_task(runner.run_once())
    for _ in range(100):
        await asyncio.sleep(0.05)
        if (await _run(factory, run.id)).status == "researching":
            break
    await research.cancel(demo_user.id, run.id)
    await asyncio.wait_for(task, timeout=30)
    final = await _run(factory, run.id)
    assert final.status == "cancelled"
    assert await research.plan(run.id) is not None, "partial results (the plan) are preserved"
    assert "run.cancelled" in [e.type for e in await _events(factory, run.id)]


async def test_cancel_queued_run(factory, research, demo_user: DemoUser) -> None:
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="quick")
    )
    cancelled = await research.cancel(demo_user.id, run.id)
    assert cancelled.status == "cancelled"


async def test_cancellation_is_noticed_quickly_even_with_a_long_heartbeat(
    factory, research, demo_user: DemoUser, credentials, settings
) -> None:
    """Regression: cancellation used to be detected only on the lease heartbeat (15 s by default)."""
    import time

    from app.services.provider_factory import ProviderFactory
    from app.workers.executor import RunExecutor
    from app.workers.runner import JobRunner

    slow_heartbeat = settings.model_copy(update={"job_heartbeat_seconds": 30, "cancel_poll_seconds": 0.2})
    executor = RunExecutor(
        factory,
        slow_heartbeat,
        credentials,
        lambda: ProviderFactory(slow_heartbeat, mock_latency=0.3),
        asyncio.Semaphore(4),
    )
    runner = JobRunner(factory, slow_heartbeat, executor)
    run = await research.create_run(
        demo_user.id, ResearchRequest(objective="Investigate vector databases", depth="deep")
    )
    task = asyncio.create_task(runner.run_once())
    for _ in range(100):
        await asyncio.sleep(0.05)
        if (await _run(factory, run.id)).status == "researching":
            break
    started = time.monotonic()
    await research.cancel(demo_user.id, run.id)
    await asyncio.wait_for(task, timeout=10)
    assert (await _run(factory, run.id)).status == "cancelled"
    assert time.monotonic() - started < 3.0
