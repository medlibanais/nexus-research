"""Research run management: creation (validation, routing, mode, limits), queries, cancellation,
deletion. Route handlers delegate here; every query is scoped to the owning user."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.models import (
    Claim,
    ClaimEvidence,
    Evaluation,
    EvidenceItem,
    ProviderConfig,
    Report,
    ResearchEvent,
    ResearchPlan,
    ResearchRun,
    ResearchTask,
    Source,
    TaskDependency,
    UserSettings,
)
from app.orchestration.budget import DEPTH_PRESETS, RunLimits
from app.orchestration.events import EventType
from app.orchestration.lifecycle import TERMINAL_RUN_STATUSES, RunStatus
from app.providers.catalog import CATALOG
from app.schemas.research import ClaimOut, EvidenceOut, ResearchRequest
from app.services.credentials import CredentialService


class ResearchService:
    def __init__(self, factory: async_sessionmaker[AsyncSession], credentials: CredentialService) -> None:
        self._factory = factory
        self._credentials = credentials

    # ------------------------------------------------------------------ creation
    async def _resolve_routing(
        self, s: AsyncSession, user_id: str, req: ResearchRequest
    ) -> tuple[dict[str, Any], str]:
        settings = await s.get(UserSettings, user_id)
        routing: dict[str, Any] = (
            {k: v.model_dump() for k, v in req.routing.items()}
            if req.routing
            else dict((settings.routing if settings else {}) or {})
        )
        search_id = req.search_provider_config_id or (
            (settings.research_defaults or {}).get("search_provider_config_id") if settings else None
        )
        if "default" not in routing:
            raise ValidationFailed(
                "No default model is configured. Choose a provider and model in Settings → Providers.",
                details={"field": "routing.default"},
            )
        if not search_id:
            raise ValidationFailed(
                "No research (search) integration is configured. Add one in Settings → Providers.",
                details={"field": "search_provider_config_id"},
            )
        return routing, search_id

    async def _check_config(
        self, s: AsyncSession, user_id: str, config_id: str, category: str
    ) -> ProviderConfig:
        config = await s.get(ProviderConfig, config_id)
        if config is None or config.user_id != user_id:
            raise ValidationFailed(
                "A referenced provider configuration does not exist.",
                details={"provider_config_id": config_id},
            )
        if config.category != category:
            raise ValidationFailed(f"Provider '{config.label}' is not a {category} provider.")
        if CATALOG[config.kind].requires_api_key and await self._credentials.resolve(config) is None:
            hint = " Session-only keys expire; re-enter it." if config.credential_mode == "session" else ""
            raise ValidationFailed(
                f"Provider '{config.label}' has no usable API key.{hint}",
                details={"provider_config_id": config_id, "reason": "missing_credential"},
            )
        return config

    async def create_run(self, user_id: str, req: ResearchRequest) -> ResearchRun:
        async with self._factory() as s:
            if req.idempotency_key:
                existing = (
                    await s.execute(
                        select(ResearchRun).where(
                            ResearchRun.user_id == user_id, ResearchRun.idempotency_key == req.idempotency_key
                        )
                    )
                ).scalar_one_or_none()
                if existing is not None:
                    return existing
            routing, search_id = await self._resolve_routing(s, user_id, req)
            kinds: set[str] = set()
            for role, target in routing.items():
                cfg = await self._check_config(s, user_id, target["provider_config_id"], "llm")
                kinds.add(cfg.kind)
                for fb in target.get("fallbacks", []):
                    kinds.add((await self._check_config(s, user_id, fb["provider_config_id"], "llm")).kind)
                if not target.get("model"):
                    raise ValidationFailed(f"No model selected for role '{role}'.")
            search = await self._check_config(s, user_id, search_id, "search")

        uses_mock = "mock" in kinds
        if uses_mock and search.kind != "fixture":
            raise ValidationFailed(
                "The mock provider can only be combined with the fixture corpus (demo mode)."
            )
        mode = "demo" if uses_mock or search.kind == "fixture" else "live"

        limits = DEPTH_PRESETS[req.depth].model_dump()
        if req.limits:
            limits.update({k: v for k, v in req.limits.model_dump().items() if v is not None})
        limits = RunLimits.model_validate(limits).model_dump()

        config = {
            "limits": limits,
            "routing": routing,
            "search_provider_config_id": search_id,
            "search_kind": search.kind,
            "preferences": {
                "source_preferences": req.source_preferences,
                "date_constraints": (
                    {
                        "from": req.date_from.isoformat() if req.date_from else None,
                        "to": req.date_to.isoformat() if req.date_to else None,
                    }
                    if (req.date_from or req.date_to)
                    else None
                ),
            },
        }
        run = ResearchRun(
            user_id=user_id,
            objective=req.objective,
            instructions=req.instructions,
            depth=req.depth,
            mode=mode,
            status=RunStatus.QUEUED.value,
            config=config,
            idempotency_key=req.idempotency_key,
            usage={},
            limitations=[],
        )
        try:
            async with self._factory() as s, s.begin():
                s.add(run)
                await s.flush()
                s.add(
                    ResearchEvent(
                        run_id=run.id,
                        seq=1,
                        type=EventType.RUN_CREATED.value,
                        task_key=None,
                        payload={"mode": mode, "depth": req.depth},
                        created_at=datetime.now(UTC),
                    )
                )
        except IntegrityError as exc:  # concurrent duplicate idempotency key
            raise Conflict("A run with this idempotency key already exists.") from exc
        return run

    # ------------------------------------------------------------------ queries
    async def get_run(self, user_id: str, run_id: str) -> ResearchRun:
        async with self._factory() as s:
            run = await s.get(ResearchRun, run_id)
        if run is None or run.user_id != user_id:
            raise NotFound("Research run not found.")  # same response for foreign runs (no IDOR oracle)
        return run

    async def list_runs(
        self, user_id: str, *, status: str | None, q: str | None, active: bool | None, limit: int, offset: int
    ) -> tuple[list[ResearchRun], int]:
        stmt = select(ResearchRun).where(ResearchRun.user_id == user_id)
        if status:
            stmt = stmt.where(ResearchRun.status.in_(status.split(",")))
        if active is True:
            stmt = stmt.where(ResearchRun.status.not_in([s.value for s in TERMINAL_RUN_STATUSES]))
        if q:
            pattern = f"%{q.replace('%', '').replace('_', '')}%"
            stmt = stmt.where(
                or_(ResearchRun.objective.ilike(pattern), ResearchRun.instructions.ilike(pattern))
            )
        async with self._factory() as s:
            total = (await s.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
            rows = list(
                (
                    await s.execute(stmt.order_by(ResearchRun.created_at.desc()).limit(limit).offset(offset))
                ).scalars()
            )
        return rows, int(total)

    async def plan(self, run_id: str) -> dict[str, Any] | None:
        async with self._factory() as s:
            row = (
                await s.execute(select(ResearchPlan).where(ResearchPlan.run_id == run_id))
            ).scalar_one_or_none()
            return row.plan if row else None

    async def tasks(self, run_id: str) -> list[tuple[ResearchTask, list[str]]]:
        async with self._factory() as s:
            tasks = list(
                (
                    await s.execute(
                        select(ResearchTask)
                        .where(ResearchTask.run_id == run_id)
                        .order_by(ResearchTask.created_at, ResearchTask.task_key)
                    )
                ).scalars()
            )
            keys = {t.id: t.task_key for t in tasks}
            deps: Iterable[TaskDependency] = (
                (
                    await s.execute(select(TaskDependency).where(TaskDependency.task_id.in_(list(keys))))
                ).scalars()
                if keys
                else []
            )
            dep_map: dict[str, list[str]] = {}
            for d in deps:
                dep_map.setdefault(d.task_id, []).append(keys.get(d.depends_on_id, "?"))
        return [(t, sorted(dep_map.get(t.id, []))) for t in tasks]

    async def sources(self, run_id: str) -> list[Source]:
        async with self._factory() as s:
            return list((await s.execute(select(Source).where(Source.run_id == run_id))).scalars())

    async def evidence(self, run_id: str) -> list[EvidenceOut]:
        async with self._factory() as s:
            rows = (
                await s.execute(
                    select(EvidenceItem, Source.handle)
                    .join(Source, Source.id == EvidenceItem.source_id)
                    .where(EvidenceItem.run_id == run_id)
                )
            ).all()
        return [
            EvidenceOut(
                handle=e.handle,
                source_handle=h,
                task_key=e.task_key,
                excerpt=e.excerpt,
                statement=e.statement,
                classification=e.classification,
                quote_verified=e.quote_verified,
                verification_status=e.verification_status,
            )
            for e, h in rows
        ]

    async def claims(self, run_id: str) -> list[ClaimOut]:
        async with self._factory() as s:
            claims = list((await s.execute(select(Claim).where(Claim.run_id == run_id))).scalars())
            links = (
                await s.execute(
                    select(ClaimEvidence.claim_id, ClaimEvidence.relation, EvidenceItem.handle, Source.handle)
                    .join(EvidenceItem, EvidenceItem.id == ClaimEvidence.evidence_id)
                    .join(Source, Source.id == EvidenceItem.source_id)
                    .where(EvidenceItem.run_id == run_id)
                )
            ).all()
        out = []
        for c in sorted(claims, key=lambda c: int(c.handle[1:]) if c.handle[1:].isdigit() else 0):
            mine = [lk for lk in links if lk[0] == c.id]
            out.append(
                ClaimOut(
                    handle=c.handle,
                    text=c.text,
                    claim_type=c.claim_type,
                    importance=c.importance,
                    section=c.section,
                    status=c.status,
                    rationale=c.rationale,
                    uncertainty=c.uncertainty,
                    supporting_evidence=sorted({e for _, rel, e, _ in mine if rel == "supports"}),
                    contradicting_evidence=sorted({e for _, rel, e, _ in mine if rel == "contradicts"}),
                    supporting_sources=sorted({src for _, rel, _, src in mine if rel == "supports"}),
                )
            )
        return out

    async def reports(self, run_id: str) -> list[Report]:
        async with self._factory() as s:
            return list(
                (
                    await s.execute(select(Report).where(Report.run_id == run_id).order_by(Report.version))
                ).scalars()
            )

    async def report(self, run_id: str, report_id: str) -> Report:
        async with self._factory() as s:
            row = await s.get(Report, report_id)
        if row is None or row.run_id != run_id:
            raise NotFound("Report not found.")
        return row

    async def evaluations(self, run_id: str) -> list[Evaluation]:
        async with self._factory() as s:
            return list(
                (
                    await s.execute(
                        select(Evaluation).where(Evaluation.run_id == run_id).order_by(Evaluation.round)
                    )
                ).scalars()
            )

    async def events_after(self, run_id: str, after_seq: int, limit: int = 500) -> list[ResearchEvent]:
        async with self._factory() as s:
            return list(
                (
                    await s.execute(
                        select(ResearchEvent)
                        .where(ResearchEvent.run_id == run_id, ResearchEvent.seq > after_seq)
                        .order_by(ResearchEvent.seq)
                        .limit(limit)
                    )
                ).scalars()
            )

    # ------------------------------------------------------------------ mutations
    async def cancel(self, user_id: str, run_id: str) -> ResearchRun:
        run = await self.get_run(user_id, run_id)
        if run.status in TERMINAL_RUN_STATUSES:
            raise Conflict(f"The run is already {run.status}.")
        async with self._factory() as s, s.begin():
            if run.status == RunStatus.QUEUED.value:
                # Not yet claimed: cancel directly (fenced on lease_version so a concurrent claim wins cleanly).
                result = await s.execute(
                    update(ResearchRun)
                    .where(
                        ResearchRun.id == run_id,
                        ResearchRun.lease_version == run.lease_version,
                        ResearchRun.status == RunStatus.QUEUED.value,
                        ResearchRun.lease_owner.is_(None),
                    )
                    .values(
                        status=RunStatus.CANCELLED.value,
                        cancel_requested=True,
                        completed_at=datetime.now(UTC),
                    )
                )
                if result.rowcount == 1:  # type: ignore[attr-defined]
                    seq = (
                        await s.execute(
                            select(func.max(ResearchEvent.seq)).where(ResearchEvent.run_id == run_id)
                        )
                    ).scalar() or 0
                    s.add(
                        ResearchEvent(
                            run_id=run_id,
                            seq=int(seq) + 1,
                            type=EventType.RUN_CANCELLED.value,
                            payload={},
                            created_at=datetime.now(UTC),
                        )
                    )
                    return await self._reload(s, run_id)
            # Running: the owning worker observes the flag on its next heartbeat and stops gracefully.
            await s.execute(update(ResearchRun).where(ResearchRun.id == run_id).values(cancel_requested=True))
            return await self._reload(s, run_id)

    @staticmethod
    async def _reload(s: AsyncSession, run_id: str) -> ResearchRun:
        run = (
            await s.execute(
                select(ResearchRun).where(ResearchRun.id == run_id).execution_options(populate_existing=True)
            )
        ).scalar_one()
        return run

    async def delete(self, user_id: str, run_id: str) -> None:
        run = await self.get_run(user_id, run_id)
        if run.status not in TERMINAL_RUN_STATUSES:
            raise Conflict("Cancel the run before deleting it.")
        async with self._factory() as s, s.begin():
            # Explicit child deletes keep behaviour identical on databases without FK cascades enabled.
            for model in (
                ResearchEvent,
                Evaluation,
                Report,
                Claim,
                EvidenceItem,
                Source,
                ResearchTask,
                ResearchPlan,
            ):
                await s.execute(delete(model).where(model.run_id == run_id))
            await s.execute(delete(ResearchRun).where(ResearchRun.id == run_id))

    def duplicate_request(self, run: ResearchRun) -> dict[str, Any]:
        """Return a ResearchRequest-shaped payload that recreates this run's configuration."""
        prefs = run.config.get("preferences", {})
        dates = prefs.get("date_constraints") or {}
        return {
            "objective": run.objective,
            "instructions": run.instructions,
            "depth": run.depth,
            "source_preferences": prefs.get("source_preferences", []),
            "date_from": dates.get("from"),
            "date_to": dates.get("to"),
            "routing": run.config.get("routing"),
            "search_provider_config_id": run.config.get("search_provider_config_id"),
        }
