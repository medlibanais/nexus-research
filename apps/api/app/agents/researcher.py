"""Research worker agent: executes one subtask (queries -> search -> retrieve -> extract evidence).

Workers are instantiated per task by the orchestrator and run concurrently. They operate within
the run's search/source/model-call budgets and their role's tool permissions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.agents.prompts import EXTRACT_SYSTEM, QUERY_SYSTEM, envelope
from app.agents.schemas import SearchQueries, WorkerFindings
from app.evidence.normalize import query_key
from app.evidence.store import SourceRecord
from app.orchestration.context import RunContext
from app.orchestration.events import EventType
from app.tools.base import ToolError
from app.tools.fetch import FetchedPage, FetchInput
from app.tools.search import SearchInput, SearchOutput


class NoUsableSources(Exception):
    pass


@dataclass
class WorkerOutcome:
    summary: str
    findings: list[dict[str, Any]]
    unresolved_questions: list[str]
    decision_summary: str
    queries: list[str]
    source_handles: list[str]
    evidence_handles: list[str]
    rejected_quotes: int
    tools_used: list[str] = field(default_factory=list)


class ResearchWorker:
    def __init__(self, ctx: RunContext, task: dict[str, Any]) -> None:
        self.ctx = ctx
        self.task = task
        self.key: str = task["id"]
        self.llm = ctx.llm["researcher"]
        self.toolbox = ctx.toolbox("researcher", self.key)

    async def _queries(self) -> list[str]:
        data = {
            "task": self.task,
            "objective": self.ctx.objective,
            "source_preferences": self.ctx.preferences.get("source_preferences", []),
            "date_constraints": self.ctx.preferences.get("date_constraints"),
            "max_queries": self.ctx.limits.max_queries_per_task,
        }
        out = await self.llm.structured(
            system=QUERY_SYSTEM,
            user=envelope("Write search queries for this subtask.", data),
            schema=SearchQueries,
            purpose="worker.queries",
            max_output_tokens=600,
        )
        unique: list[str] = []
        for q in out.queries:
            k = query_key(q)
            if k and k not in self.ctx.searched_queries and q not in unique:
                unique.append(q)
                self.ctx.searched_queries.add(k)
        return unique[: self.ctx.limits.max_queries_per_task]

    async def _fetch(self, url: str) -> FetchedPage:
        page = await self.toolbox.invoke("fetch_page", FetchInput(url=url), summary=url)
        assert isinstance(page, FetchedPage)
        return page

    async def run(self) -> WorkerOutcome:
        ctx = self.ctx
        queries = await self._queries()
        hits: list[tuple[str, str]] = []
        for query in queries:
            ctx.check_cancelled()
            try:
                result = await self.toolbox.invoke(
                    "web_search", SearchInput(query=query, max_results=5), summary=query
                )
            except ToolError:
                continue  # other queries may still succeed; the failure is recorded as a tool event
            assert isinstance(result, SearchOutput)
            hits.extend((h.url, h.title) for h in result.hits)

        sources: list[SourceRecord] = []
        seen: set[str] = set()
        for url, _title in hits:
            if len(sources) >= ctx.limits.max_sources_per_task:
                break
            if url in seen:
                continue
            seen.add(url)
            ctx.check_cancelled()
            record, new = await ctx.store.get_or_fetch(url, self._fetch)
            if record is None:
                continue
            sources.append(record)
            if new:
                await ctx.events.emit(
                    EventType.SOURCE_RETRIEVED,
                    {
                        "handle": record.handle,
                        "title": record.title,
                        "url": record.url,
                        "domain": record.domain,
                        "quality": record.quality,
                        "is_fixture": record.is_fixture,
                    },
                    task_key=self.key,
                )

        if not sources:
            raise NoUsableSources("no usable sources were retrieved for this task")

        data = {
            "task": self.task,
            "objective": ctx.objective,
            "sources": [
                {
                    "handle": s.handle,
                    "title": s.title,
                    "url": s.url,
                    "published_at": s.published_at,
                    "source_type": s.source_type,
                    "text": s.text,
                }
                for s in sources
            ],
        }
        extracted = await self.llm.structured(
            system=EXTRACT_SYSTEM,
            user=envelope("Extract evidence-backed findings for this subtask.", data),
            schema=WorkerFindings,
            purpose="worker.extract",
        )
        rejected = 0
        allowed = {s.handle for s in sources}
        findings: list[dict[str, Any]] = []
        evidence_handles: list[str] = []
        for finding in extracted.findings:
            handles: list[str] = []
            for ev in finding.evidence:
                if ev.source not in allowed:
                    rejected += 1
                    continue
                record_ev = await ctx.store.add_evidence(
                    task_key=self.key,
                    source_handle=ev.source,
                    quote=ev.quote,
                    statement=finding.statement,
                    classification=ev.classification,
                )
                if record_ev is None:
                    rejected += 1
                else:
                    handles.append(record_ev.handle)
                    if record_ev.handle not in evidence_handles:
                        evidence_handles.append(record_ev.handle)
            findings.append(
                {
                    "statement": finding.statement,
                    "evidence": handles,
                    "confidence": finding.confidence if handles else "low",
                    "is_opinion": finding.is_opinion,
                    "status": "evidenced" if handles else "unverified",
                }
            )
        if evidence_handles:
            await ctx.events.emit(
                EventType.EVIDENCE_EXTRACTED,
                {
                    "count": len(evidence_handles),
                    "handles": evidence_handles,
                    "rejected_quotes": rejected,
                },
                task_key=self.key,
            )
        return WorkerOutcome(
            summary=extracted.summary,
            findings=findings,
            unresolved_questions=extracted.unresolved_questions,
            decision_summary=extracted.decision_summary
            or f"Ran {len(queries)} queries, used {len(sources)} sources, kept {len(evidence_handles)} evidence items.",
            queries=queries,
            source_handles=[s.handle for s in sources],
            evidence_handles=evidence_handles,
            rejected_quotes=rejected,
            tools_used=sorted({i.tool for i in self.toolbox.invocations}),
        )
