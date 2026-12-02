"""Single-agent research baseline used for benchmark comparison.

One agent, no planner, no parallel workers, no claim verification, no judge and no revision:
  1. one model call proposes search queries for the whole objective;
  2. the same search integration, SSRF-safe fetcher, prompt-injection filter and evidence store as the
     multi-agent system retrieve up to the same ``max_sources`` limit;
  3. one model call writes the report from the retrieved sources.

Shared infrastructure (tools, safety filtering, citation validation of the final text) is identical
for both systems so the comparison isolates the architecture, not the plumbing.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.agents.prompts import BASELINE_SYSTEM, QUERY_SYSTEM, envelope
from app.agents.schemas import SearchQueries, SynthesisOutput
from app.evidence.citations import validate_citations
from app.evidence.store import EvidenceStore, SourceRecord
from app.orchestration.budget import BudgetExceeded, RunBudget, RunLimits
from app.providers.client import LLMClient
from app.tools.base import ToolBox, ToolError
from app.tools.fetch import FetchedPage, FetchInput
from app.tools.search import SearchInput, SearchOutput


@dataclass
class BaselineResult:
    markdown: str
    sources: dict[str, SourceRecord]
    cited: list[str]
    invalid_citations: list[str]
    removed_links: list[str]
    usage: dict[str, Any]
    duration_seconds: float
    completed: bool
    error: str | None = None
    queries: list[str] = field(default_factory=list)


def render_report(draft: SynthesisOutput, cited: list[str], store: EvidenceStore, demo: bool) -> str:
    """Same section vocabulary as the multi-agent report, so both are scored identically."""
    parts = [f"# {draft.title.strip()}", ""]
    if demo:
        parts += ["> **Demonstration output.** Single-agent baseline over the synthetic fixture corpus.", ""]

    def section(heading: str, body: str) -> None:
        if body.strip():
            parts.extend([f"## {heading}", "", body.strip(), ""])

    section("Executive summary", draft.executive_summary)
    section("Key findings", "\n".join(f"- {f}" for f in draft.key_findings))
    for s in draft.sections:
        section(s.heading.strip(), s.markdown)
    section("Recommendations", "\n".join(f"- {r}" for r in draft.recommendations))
    section("Limitations and uncertainty", "\n".join(f"- {item}" for item in draft.limitations))
    section("Open questions", "\n".join(f"- {q}" for q in draft.open_questions))
    refs = [
        f"- **[{h}]** {store.sources[h].title or store.sources[h].url}. <{store.sources[h].url}>"
        for h in cited
    ]
    section("References", "\n".join(refs) if refs else "No sources were cited.")
    return "\n".join(parts).strip() + "\n"


class SingleAgentBaseline:
    def __init__(
        self,
        *,
        llm: LLMClient,
        tools: ToolBox,
        store: EvidenceStore,
        limits: RunLimits,
        budget: RunBudget,
        demo: bool,
        results_per_query: int = 10,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.store = store
        self.limits = limits
        self.budget = budget
        self.demo = demo
        self.results_per_query = results_per_query

    async def _fetch(self, url: str) -> FetchedPage:
        page = await self.tools.invoke("fetch_page", FetchInput(url=url), summary=url)
        assert isinstance(page, FetchedPage)
        return page

    async def run(self, objective: str) -> BaselineResult:
        started = time.monotonic()
        queries: list[str] = []
        try:
            planned = await self.llm.structured(
                system=QUERY_SYSTEM,
                user=envelope(
                    "Propose web search queries for this research objective.",
                    {
                        "objective": objective,
                        "task": {"title": "Overview", "questions": [objective]},
                        "max_queries": min(4, self.limits.max_search_requests),
                    },
                ),
                schema=SearchQueries,
                purpose="worker.queries",
                max_output_tokens=600,
            )
            queries = list(dict.fromkeys(planned.queries))[: max(1, self.limits.max_search_requests)]
            urls: list[str] = []
            for q in queries:
                try:
                    out = await self.tools.invoke(
                        "web_search", SearchInput(query=q, max_results=self.results_per_query), summary=q
                    )
                except ToolError:
                    continue
                assert isinstance(out, SearchOutput)
                urls.extend(h.url for h in out.hits if h.url not in urls)
            for url in urls:
                if self.store.limit_reached:
                    break
                await self.store.get_or_fetch(url, self._fetch)
            sources = list(self.store.sources.values())
            draft = await self.llm.structured(
                system=BASELINE_SYSTEM,
                user=envelope(
                    "Write a cited research report for the objective using only these sources.",
                    {
                        "objective": objective,
                        "sources": [
                            {"handle": s.handle, "title": s.title, "url": s.url, "text": s.text}
                            for s in sources
                        ],
                    },
                ),
                schema=SynthesisOutput,
                purpose="baseline",
                max_output_tokens=4000,
            )
        except BudgetExceeded as exc:
            return self._result(
                "", [], [], [], started, completed=False, error=f"budget: {exc.limit}", queries=queries
            )

        known = set(self.store.sources)
        known_urls = {s.url for s in self.store.sources.values()}
        raw = "\n".join(
            [
                draft.executive_summary,
                *draft.key_findings,
                *(s.markdown for s in draft.sections),
                *draft.recommendations,
            ]
        )
        generated = validate_citations(raw, known, known_urls)
        # The final text goes through the same citation validation as the multi-agent report.
        cleaned = SynthesisOutput(
            title=draft.title,
            executive_summary=validate_citations(draft.executive_summary, known, known_urls).text,
            key_findings=[validate_citations(f, known, known_urls).text for f in draft.key_findings],
            sections=[
                s.model_copy(update={"markdown": validate_citations(s.markdown, known, known_urls).text})
                for s in draft.sections
            ],
            recommendations=[validate_citations(r, known, known_urls).text for r in draft.recommendations],
            limitations=draft.limitations,
            open_questions=draft.open_questions,
        )
        cited = sorted(generated.cited, key=lambda h: int(h[1:]) if h[1:].isdigit() else 0)
        markdown = render_report(cleaned, cited, self.store, self.demo)
        return self._result(
            markdown,
            cited,
            generated.invalid,
            generated.removed_links,
            started,
            completed=True,
            queries=queries,
        )

    def _result(
        self,
        markdown: str,
        cited: list[str],
        invalid: list[str],
        removed: list[str],
        started: float,
        *,
        completed: bool,
        error: str | None = None,
        queries: list[str] | None = None,
    ) -> BaselineResult:
        return BaselineResult(
            markdown=markdown,
            sources=dict(self.store.sources),
            cited=cited,
            invalid_citations=invalid,
            removed_links=removed,
            usage=self.budget.snapshot(),
            duration_seconds=round(time.monotonic() - started, 3),
            completed=completed,
            error=error,
            queries=queries or [],
        )
