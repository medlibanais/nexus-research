from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Header, Query, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse
from sse_starlette.sse import EventSourceResponse

from app.api.deps import ContainerDep, PrincipalDep
from app.core.errors import NotFound
from app.orchestration.events import TERMINAL_EVENTS, EventType
from app.orchestration.lifecycle import TERMINAL_RUN_STATUSES
from app.orchestration.task_graph import topological_levels
from app.schemas.research import (
    ClaimOut,
    EvaluationOut,
    EventOut,
    EvidenceOut,
    Page,
    ReportOut,
    ResearchRequest,
    RunDetail,
    RunSummary,
    SourceOut,
    TaskOut,
)
from app.services.exports import export_json, export_markdown

router = APIRouter(prefix="/runs", tags=["research"])


@router.post("", response_model=RunDetail, status_code=status.HTTP_201_CREATED)
async def create_run(body: ResearchRequest, principal: PrincipalDep, container: ContainerDep) -> RunDetail:
    run = await container.research.create_run(principal.user.id, body)
    return RunDetail.model_validate(run, from_attributes=True)


@router.get("", response_model=Page[RunSummary])
async def list_runs(
    principal: PrincipalDep,
    container: ContainerDep,
    status_filter: str | None = Query(default=None, alias="status", max_length=200),
    q: str | None = Query(default=None, max_length=200),
    active: bool | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[RunSummary]:
    rows, total = await container.research.list_runs(
        principal.user.id, status=status_filter, q=q, active=active, limit=limit, offset=offset
    )
    return Page[RunSummary](
        items=[RunSummary.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.get("/{run_id}", response_model=RunDetail)
async def get_run(run_id: str, principal: PrincipalDep, container: ContainerDep) -> RunDetail:
    run = await container.research.get_run(principal.user.id, run_id)
    detail = RunDetail.model_validate(run, from_attributes=True)
    detail.plan = await container.research.plan(run.id)
    return detail


@router.post("/{run_id}/cancel", response_model=RunDetail)
async def cancel_run(run_id: str, principal: PrincipalDep, container: ContainerDep) -> RunDetail:
    run = await container.research.cancel(principal.user.id, run_id)
    return RunDetail.model_validate(run, from_attributes=True)


@router.delete("/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_run(run_id: str, principal: PrincipalDep, container: ContainerDep) -> None:
    await container.research.delete(principal.user.id, run_id)


@router.get("/{run_id}/duplicate")
async def duplicate_run(run_id: str, principal: PrincipalDep, container: ContainerDep) -> dict[str, Any]:
    run = await container.research.get_run(principal.user.id, run_id)
    return container.research.duplicate_request(run)


@router.get("/{run_id}/tasks", response_model=list[TaskOut])
async def get_tasks(run_id: str, principal: PrincipalDep, container: ContainerDep) -> list[TaskOut]:
    await container.research.get_run(principal.user.id, run_id)
    out = []
    for task, deps in await container.research.tasks(run_id):
        item = TaskOut.model_validate(task)
        item.depends_on = deps
        out.append(item)
    return out


@router.get("/{run_id}/graph")
async def get_graph(run_id: str, principal: PrincipalDep, container: ContainerDep) -> dict[str, Any]:
    """Task DAG with live statuses (reflects persisted backend state, used by the workflow view)."""
    await container.research.get_run(principal.user.id, run_id)
    tasks = await container.research.tasks(run_id)
    deps = {t.task_key: d for t, d in tasks}
    return {
        "nodes": [
            {
                "id": t.task_key,
                "title": t.title,
                "status": t.status,
                "origin": t.origin,
                "revision_round": t.revision_round,
                "attempts": t.attempts,
            }
            for t, _ in tasks
        ],
        "edges": [{"from": d, "to": t} for t, ds in deps.items() for d in ds],
        "levels": topological_levels(deps) if deps else [],
    }


@router.get("/{run_id}/sources", response_model=list[SourceOut])
async def get_sources(run_id: str, principal: PrincipalDep, container: ContainerDep) -> list[SourceOut]:
    await container.research.get_run(principal.user.id, run_id)
    rows = await container.research.sources(run_id)
    return sorted((SourceOut.model_validate(s) for s in rows), key=lambda s: int(s.handle[1:]))


@router.get("/{run_id}/evidence", response_model=list[EvidenceOut])
async def get_evidence(run_id: str, principal: PrincipalDep, container: ContainerDep) -> list[EvidenceOut]:
    await container.research.get_run(principal.user.id, run_id)
    return sorted(await container.research.evidence(run_id), key=lambda e: int(e.handle[1:]))


@router.get("/{run_id}/claims", response_model=list[ClaimOut])
async def get_claims(run_id: str, principal: PrincipalDep, container: ContainerDep) -> list[ClaimOut]:
    await container.research.get_run(principal.user.id, run_id)
    return await container.research.claims(run_id)


@router.get("/{run_id}/reports", response_model=list[ReportOut])
async def get_reports(run_id: str, principal: PrincipalDep, container: ContainerDep) -> list[ReportOut]:
    await container.research.get_run(principal.user.id, run_id)
    return [ReportOut.model_validate(r) for r in await container.research.reports(run_id)]


@router.get("/{run_id}/reports/{report_id}", response_model=ReportOut)
async def get_report(
    run_id: str, report_id: str, principal: PrincipalDep, container: ContainerDep
) -> ReportOut:
    await container.research.get_run(principal.user.id, run_id)
    return ReportOut.model_validate(await container.research.report(run_id, report_id))


@router.get("/{run_id}/evaluations", response_model=list[EvaluationOut])
async def get_evaluations(
    run_id: str, principal: PrincipalDep, container: ContainerDep
) -> list[EvaluationOut]:
    await container.research.get_run(principal.user.id, run_id)
    return [EvaluationOut.model_validate(e) for e in await container.research.evaluations(run_id)]


@router.get("/{run_id}/events", response_model=list[EventOut])
async def get_events(
    run_id: str,
    principal: PrincipalDep,
    container: ContainerDep,
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=1000),
) -> list[EventOut]:
    await container.research.get_run(principal.user.id, run_id)
    return [
        EventOut(id=e.seq, type=e.type, task_key=e.task_key, payload=e.payload, created_at=e.created_at)
        for e in await container.research.events_after(run_id, after, limit)
    ]


@router.get("/{run_id}/events/stream")
async def stream_events(
    run_id: str,
    request: Request,
    principal: PrincipalDep,
    container: ContainerDep,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after: int = Query(default=0, ge=0),
) -> EventSourceResponse:
    """Server-Sent Events with replay. Authenticated by the session cookie (no tokens in URLs).

    Resumes after ``Last-Event-ID`` (sent automatically by EventSource on reconnect) or ``after``.
    Events are read from the persisted event log, so a client can disconnect and reconnect at any
    time — including to a different API instance — without missing events.
    """
    await container.research.get_run(principal.user.id, run_id)
    start = int(last_event_id) if last_event_id and last_event_id.isdigit() else after
    session_token = request.cookies.get(container.settings.session_cookie_name, "")

    async def generator() -> AsyncIterator[dict[str, Any]]:
        cursor = start
        idle_checks = 0
        while True:
            if await request.is_disconnected():
                return
            events = await container.research.events_after(run_id, cursor, 200)
            for e in events:
                cursor = e.seq
                yield {
                    "id": str(e.seq),
                    "event": e.type,
                    "data": json.dumps(
                        {
                            "id": e.seq,
                            "type": e.type,
                            "task_key": e.task_key,
                            "payload": e.payload,
                            "created_at": e.created_at.isoformat(),
                        },
                        default=str,
                    ),
                }
                if e.type in {t.value for t in TERMINAL_EVENTS}:
                    return
            if not events:
                idle_checks += 1
                if idle_checks % 20 == 0:
                    # Periodically re-validate the session and the run's terminal state.
                    if await container.auth.resolve(session_token) is None:
                        return
                    run = await container.research.get_run(principal.user.id, run_id)
                    if run.status in TERMINAL_RUN_STATUSES and not await container.research.events_after(
                        run_id, cursor, 1
                    ):
                        return
                await asyncio.sleep(0.5)

    return EventSourceResponse(
        generator(), ping=15, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )


@router.get("/{run_id}/export")
async def export(
    run_id: str,
    principal: PrincipalDep,
    container: ContainerDep,
    format: str = Query(default="markdown", pattern="^(markdown|json)$"),
) -> Response:
    run = await container.research.get_run(principal.user.id, run_id)
    if format == "json":
        data = await export_json(container.research, run)
        return JSONResponse(
            data, headers={"Content-Disposition": f'attachment; filename="nexus-{run.id[:8]}.json"'}
        )
    try:
        text = await export_markdown(container.research, run)
    except NotFound:
        raise
    return PlainTextResponse(
        text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="nexus-{run.id[:8]}.md"'},
    )


_ = EventType  # re-exported for OpenAPI consumers via schema docs
