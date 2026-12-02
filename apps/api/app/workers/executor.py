"""Executes one claimed research run: builds its context, restores persisted progress, runs the
LangGraph workflow, keeps the lease alive and records the outcome.

Delivery semantics: at-least-once execution of a run with fenced writes. A run whose worker dies is
re-claimed after its lease expires and resumes from persisted progress (completed tasks, sources
and evidence are reused; in-flight tasks restart). The previous worker's later writes fail the
lease-version check, so it cannot overwrite the new owner's state.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger, scrub_text
from app.evidence.store import EvidenceRecord, EvidenceStore, SourceRecord
from app.models import ProviderConfig, ResearchRun
from app.orchestration.budget import RunBudget, RunLimits
from app.orchestration.context import AGENT_ROLES, RunCancelled, RunContext
from app.orchestration.events import EventEmitter, EventType
from app.orchestration.graph import WorkflowFailure, WorkflowState, _task_view, build_graph
from app.orchestration.lifecycle import TERMINAL_RUN_STATUSES, RunStatus
from app.providers.base import LLMProvider, ProviderError
from app.providers.client import CallRecord, LLMClient, ModelTarget
from app.providers.retry import RetryPolicy
from app.repositories.research import LeaseLost, RunRepository
from app.services.credentials import CredentialService
from app.services.provider_factory import ProviderFactory
from app.tools.base import Tool
from app.tools.calculator import CalculatorTool
from app.tools.fetch import FetchPageTool, PageFetcher
from app.tools.search import WebSearchTool

log = get_logger("worker.executor")
GRAPH = build_graph()


class RunExecutor:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        credentials: CredentialService,
        provider_factory: Callable[[], ProviderFactory],
        llm_semaphore: asyncio.Semaphore,
        *,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        self._factory = factory
        self._settings = settings
        self._credentials = credentials
        self._provider_factory = provider_factory
        self._llm_semaphore = llm_semaphore
        self._retry = retry_policy or RetryPolicy()

    # ------------------------------------------------------------------ context
    async def _configs(self, run: ResearchRun) -> dict[str, ProviderConfig]:
        routing: dict[str, Any] = run.config.get("routing", {})
        ids = {run.config.get("search_provider_config_id")}
        for target in routing.values():
            ids.add(target.get("provider_config_id"))
            ids.update(f.get("provider_config_id") for f in target.get("fallbacks", []))
        ids.discard(None)
        async with self._factory() as s:
            rows = (
                await s.execute(
                    select(ProviderConfig).where(
                        ProviderConfig.id.in_(ids), ProviderConfig.user_id == run.user_id
                    )
                )
            ).scalars()
            return {r.id: r for r in rows}

    async def _build_context(self, run: ResearchRun, repo: RunRepository, pf: ProviderFactory) -> RunContext:
        configs = await self._configs(run)
        limits = RunLimits.model_validate(run.config["limits"])
        budget = RunBudget(limits, prior_usage=run.usage or {})
        emitter = EventEmitter(repo.append_event, start_seq=await repo.max_event_seq())
        providers: dict[str, LLMProvider] = {}

        async def provider_for(config_id: str) -> tuple[LLMProvider, ProviderConfig]:
            config = configs.get(config_id)
            if config is None:
                raise WorkflowFailure(
                    "provider_missing", "A provider configuration used by this run was deleted."
                )
            if config_id not in providers:
                key = await self._credentials.resolve(config)
                providers[config_id] = pf.llm(
                    config.kind, api_key=key, base_url=config.base_url, params=config.params
                )
            return providers[config_id], config

        async def usage_sink(record: CallRecord) -> None:
            await repo.add_usage(record)
            if record.fallback_used and record.success:
                await emitter.emit(
                    EventType.MODEL_FALLBACK,
                    {"role": record.role, "model": record.model, "provider": record.provider_kind},
                )

        routing: dict[str, Any] = run.config["routing"]
        clients: dict[str, LLMClient] = {}
        for role in AGENT_ROLES:
            target = routing.get(role) or routing["default"]
            provider, cfg = await provider_for(target["provider_config_id"])
            fallbacks = []
            for fb in target.get("fallbacks", []):
                fb_provider, fb_cfg = await provider_for(fb["provider_config_id"])
                fallbacks.append(
                    ModelTarget(
                        fb_provider,
                        fb["model"],
                        fb_cfg.params.get("temperature"),
                        fb_cfg.params.get("pricing"),
                    )
                )
            clients[role] = LLMClient(
                role=role,
                primary=ModelTarget(
                    provider, target["model"], cfg.params.get("temperature"), cfg.params.get("pricing")
                ),
                fallbacks=fallbacks,
                retry=self._retry,
                budget=budget,
                usage_sink=usage_sink,
                semaphore=self._llm_semaphore,
            )

        search_cfg = configs.get(run.config.get("search_provider_config_id", ""))
        if search_cfg is None:
            raise WorkflowFailure(
                "search_missing", "The research integration used by this run is not configured."
            )
        search_key = await self._credentials.resolve(search_cfg)
        backend = pf.search(search_cfg.kind, api_key=search_key)
        fetcher = PageFetcher(
            client=None if backend.is_fixture else pf.http_client(self._settings.fetch_timeout_seconds),
            corpus=pf.corpus(),
            max_bytes=self._settings.fetch_max_bytes,
            timeout_seconds=self._settings.fetch_timeout_seconds,
            allow_network=not backend.is_fixture,
        )
        tools: dict[str, Tool] = {
            "web_search": WebSearchTool(backend),
            "fetch_page": FetchPageTool(fetcher),
            "calculator": CalculatorTool(),
        }
        store = EvidenceStore(
            max_sources=limits.max_sources,
            max_chars_per_source=limits.max_content_chars_per_source,
            persist_source=repo.insert_source,
            persist_evidence=repo.insert_evidence,
        )
        return RunContext(
            run_id=run.id,
            mode=run.mode,
            objective=run.objective,
            instructions=run.instructions,
            preferences=run.config.get("preferences", {}),
            limits=limits,
            llm=clients,
            tools=tools,
            store=store,
            budget=budget,
            repo=repo,
            events=emitter,
        )

    async def _restore(self, ctx: RunContext, repo: RunRepository, run: ResearchRun) -> WorkflowState:
        state: WorkflowState = {
            "run_id": run.id,
            "revision_round": run.revision_round,
            "limitations": [],
            "errors": [],
        }
        plan = await repo.load_plan()
        if plan is None:
            return state
        interrupted = await repo.reset_interrupted_tasks()
        tasks = await repo.load_tasks()
        sources = await repo.load_sources()
        evidence = await repo.load_evidence()
        src_by_id = {s.id: s for s in sources}
        ctx.store.restore(
            [
                SourceRecord(
                    handle=s.handle,
                    url=s.url,
                    canonical_url=s.canonical_url,
                    domain=s.domain,
                    title=s.title,
                    author=s.author,
                    published_at=s.published_at,
                    retrieved_at=s.retrieved_at.isoformat(),
                    source_type=s.source_type,
                    fingerprint=s.fingerprint,
                    retrieval_status=s.retrieval_status,
                    quality=s.quality,
                    is_fixture=s.is_fixture,
                    text=s.excerpt,
                    id=s.id,
                )
                for s in sources
            ],
            [
                EvidenceRecord(
                    handle=e.handle,
                    source_handle=src_by_id[e.source_id].handle,
                    task_key=e.task_key,
                    excerpt=e.excerpt,
                    statement=e.statement,
                    classification=e.classification,
                    quote_verified=e.quote_verified,
                    verification_status=e.verification_status,
                    id=e.id,
                )
                for e in evidence
                if e.source_id in src_by_id
            ],
        )
        state["plan"] = plan
        state["tasks"] = {
            t.task_key: _task_view(
                t.spec, t.status, origin=t.origin, attempts=t.attempts, error=t.error, **(t.result or {})
            )
            for t in tasks
        }
        state["sources"] = {h: s.public() for h, s in ctx.store.sources.items()}
        state["evidence"] = {h: vars(e).copy() for h, e in ctx.store.evidence.items()}
        await ctx.events.emit(
            EventType.RUN_RESUMED,
            {
                "completed_tasks": [t.task_key for t in tasks if t.status == "completed"],
                "restarted_tasks": interrupted,
                "sources": len(sources),
                "evidence": len(evidence),
            },
        )
        return state

    # ------------------------------------------------------------------ execution
    async def execute(self, run_id: str, lease_version: int) -> str | None:
        repo = RunRepository(self._factory, run_id, lease_version)
        run = await repo.load_run()
        if run.status in TERMINAL_RUN_STATUSES:
            return run.status
        pf = self._provider_factory()
        heartbeat: asyncio.Task[None] | None = None
        cancel_requested = asyncio.Event()
        try:
            try:
                ctx = await self._build_context(run, repo, pf)
            except (ProviderError, WorkflowFailure) as exc:
                await self._fail(repo, run, exc)
                return RunStatus.FAILED.value
            if run.attempts <= 1 and run.status == RunStatus.QUEUED.value:
                await ctx.events.emit(
                    EventType.RUN_STARTED,
                    {"mode": run.mode, "depth": run.depth, "limits": ctx.limits.model_dump()},
                )
            state = await self._restore(ctx, repo, run)
            graph_task = asyncio.create_task(
                GRAPH.ainvoke(state, config={"recursion_limit": 250}, context=ctx)
            )
            heartbeat = asyncio.create_task(self._heartbeat(repo, ctx, graph_task, cancel_requested))
            try:
                await graph_task
            except (RunCancelled, asyncio.CancelledError):
                if not cancel_requested.is_set() and not ctx.cancel_event.is_set():
                    raise
                await self._cancelled(repo, ctx)
                return RunStatus.CANCELLED.value
            except WorkflowFailure as exc:
                await self._fail(repo, run, exc, ctx)
                return RunStatus.FAILED.value
            except ProviderError as exc:
                await self._fail(repo, run, exc, ctx)
                return RunStatus.FAILED.value
            return (await repo.load_run()).status
        except LeaseLost:
            log.warning("lease_lost", run_id=run_id)
            return None
        except Exception as exc:
            log.exception("run_crashed", run_id=run_id, error_type=type(exc).__name__)
            with contextlib.suppress(LeaseLost):
                await self._fail(repo, run, exc)
            return RunStatus.FAILED.value
        finally:
            if heartbeat is not None:
                heartbeat.cancel()
                with contextlib.suppress(asyncio.CancelledError, LeaseLost):
                    await heartbeat
            await pf.aclose()

    async def _heartbeat(
        self,
        repo: RunRepository,
        ctx: RunContext,
        graph_task: asyncio.Task[Any],
        cancel_requested: asyncio.Event,
    ) -> None:
        # Cancellation is polled frequently (cheap read); the lease is renewed on the slower heartbeat.
        poll = min(self._settings.cancel_poll_seconds, self._settings.job_heartbeat_seconds)
        loop = asyncio.get_running_loop()
        next_heartbeat = 0.0
        while not graph_task.done():
            try:
                if loop.time() >= next_heartbeat:
                    cancel = await repo.heartbeat(self._settings.job_lease_seconds)
                    next_heartbeat = loop.time() + self._settings.job_heartbeat_seconds
                else:
                    cancel = await repo.cancel_requested()
            except LeaseLost:
                graph_task.cancel()
                return
            if cancel:
                cancel_requested.set()
                ctx.cancel_event.set()
                graph_task.cancel()
                return
            await asyncio.sleep(poll)

    async def _cancelled(self, repo: RunRepository, ctx: RunContext) -> None:
        for task in await repo.load_tasks():
            if task.status in {"pending", "running"}:
                await repo.update_task(task.task_key, status="cancelled")
        snapshot = ctx.budget.snapshot()
        await repo.set_status(
            RunStatus.CANCELLED.value,
            usage=snapshot,
            completed_at=datetime.now(UTC),
            lease_owner=None,
            lease_expires_at=None,
            limitations=["The run was cancelled by the user; partial results were preserved."],
        )
        await ctx.events.emit(EventType.RUN_CANCELLED, {"usage": snapshot})

    async def _fail(
        self, repo: RunRepository, run: ResearchRun, exc: Exception, ctx: RunContext | None = None
    ) -> None:
        if isinstance(exc, WorkflowFailure):
            code, message = exc.code, exc.message
        elif isinstance(exc, ProviderError):
            detail = scrub_text(exc.message)[:300]
            code, message = (
                f"provider_{exc.kind.value}",
                f"{exc.user_message()} [{exc.provider or 'provider'}] {detail}",
            )
        else:
            code, message = (
                "internal_error",
                "An internal error stopped this run. Partial results were preserved.",
            )
        current = (await repo.load_run()).status
        if current in TERMINAL_RUN_STATUSES:
            return
        usage = ctx.budget.snapshot() if ctx else run.usage
        await repo.set_status(
            RunStatus.FAILED.value,
            error_code=code,
            error_message=message,
            usage=usage,
            completed_at=datetime.now(UTC),
            lease_owner=None,
            lease_expires_at=None,
        )
        if ctx is not None:
            await ctx.events.emit(EventType.RUN_FAILED, {"code": code, "message": message})
        else:
            emitter = EventEmitter(repo.append_event, start_seq=await repo.max_event_seq())
            await emitter.emit(EventType.RUN_FAILED, {"code": code, "message": message})
