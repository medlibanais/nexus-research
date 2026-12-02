"""Report exports (Markdown and structured JSON).

Exports contain research content only. They exclude credentials, provider configuration ids,
base URLs, internal lease/worker data and raw prompts; model routing is reduced to model names.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.core.errors import NotFound
from app.models import ResearchRun
from app.services.research import ResearchService

EXPORT_SCHEMA_VERSION = "1.0"


async def _final_report(service: ResearchService, run: ResearchRun) -> Any:
    reports = await service.reports(run.id)
    if not reports:
        raise NotFound("This run has no report to export.")
    return next((r for r in reports if r.id == run.final_report_id), reports[-1])


async def export_markdown(service: ResearchService, run: ResearchRun) -> str:
    report = await _final_report(service, run)
    status_note = {
        "final": "Final report (passed evaluation).",
        "best_effort": "Best-effort report: did not pass the quality bar; see limitations.",
        "partial": "Partial results only.",
        "draft": "Draft report (run not finished).",
    }.get(report.kind, report.kind)
    header = (
        f"<!-- Exported from Nexus Research on {datetime.now(UTC).isoformat(timespec='seconds')} | "
        f"run {run.id} | status {run.status} | report v{report.version} -->\n\n"
    )
    return header + f"_{status_note}_\n\n" + str(report.markdown)


async def export_json(service: ResearchService, run: ResearchRun) -> dict[str, Any]:
    report = await _final_report(service, run)
    tasks = await service.tasks(run.id)
    evaluations = await service.evaluations(run.id)
    routing = run.config.get("routing", {})
    return {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "exported_at": datetime.now(UTC).isoformat(),
        "run": {
            "id": run.id,
            "objective": run.objective,
            "instructions": run.instructions,
            "depth": run.depth,
            "mode": run.mode,
            "status": run.status,
            "created_at": run.created_at.isoformat(),
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "final_score": run.final_score,
            "revision_rounds": run.revision_round,
            "limitations": run.limitations,
            "models": {role: target.get("model") for role, target in routing.items()},
            "limits": run.config.get("limits", {}),
            "usage": {k: v for k, v in (run.usage or {}).items()},
        },
        "plan": await service.plan(run.id),
        "tasks": [
            {
                "id": t.task_key,
                "title": t.title,
                "status": t.status,
                "origin": t.origin,
                "depends_on": deps,
                "attempts": t.attempts,
                "summary": (t.result or {}).get("summary"),
                "findings": (t.result or {}).get("findings", []),
                "error": t.error,
            }
            for t, deps in tasks
        ],
        "sources": [
            {
                "handle": s.handle,
                "url": s.url,
                "title": s.title,
                "author": s.author,
                "published_at": s.published_at,
                "retrieved_at": s.retrieved_at.isoformat(),
                "source_type": s.source_type,
                "quality": s.quality,
                "is_fixture": s.is_fixture,
            }
            for s in await service.sources(run.id)
        ],
        "evidence": [e.model_dump() for e in await service.evidence(run.id)],
        "claims": [c.model_dump() for c in await service.claims(run.id)],
        "report": {
            "version": report.version,
            "kind": report.kind,
            "title": report.title,
            "markdown": report.markdown,
            "cited_sources": report.structure.get("cited_sources", []),
        },
        "evaluations": [
            {
                "round": e.round,
                "overall_score": e.overall_score,
                "decision": e.decision,
                "dimension_scores": e.result.get("dimension_scores"),
                "hard_failures": e.result.get("hard_failures"),
                "deficiencies": e.result.get("deficiencies"),
            }
            for e in evaluations
        ],
    }
