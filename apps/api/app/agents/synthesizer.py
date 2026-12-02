"""Synthesis agent + deterministic report assembly.

The model writes the narrative (summary, sections, findings). Everything factual about the run
itself — methodology, verification table, references, limitations detected by the system — is
generated deterministically from recorded data, and all citations are validated against the
evidence store before the report is persisted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.agents.prompts import SYNTHESIS_SYSTEM, envelope
from app.agents.schemas import SynthesisOutput
from app.evidence.citations import validate_citations
from app.orchestration.context import RunContext

DEMO_NOTICE = (
    "> **Demonstration output.** Produced by the deterministic mock provider over a synthetic fixture "
    "corpus. It demonstrates the workflow only and is not genuine research."
)
STATUS_LABEL = {
    "supported": "Supported",
    "partially_supported": "Partially supported",
    "contradicted": "Contradicted",
    "insufficient_evidence": "Insufficient evidence",
    "unverified": "Unverified",
}


@dataclass
class AssembledReport:
    title: str
    markdown: str
    structure: dict[str, Any]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "section"


class SynthesizerAgent:
    def __init__(self, ctx: RunContext) -> None:
        self.ctx = ctx
        self.llm = ctx.llm["synthesizer"]

    async def run(
        self,
        *,
        plan: dict[str, Any],
        analysis: dict[str, Any],
        claims: list[dict[str, Any]],
        calculations: list[dict[str, Any]],
        revision_instructions: list[str],
    ) -> SynthesisOutput:
        store = self.ctx.store
        cited_sources = {
            store.evidence[h].source_handle
            for c in claims
            for h in c.get("evidence", [])
            if h in store.evidence
        }
        cited_sources |= {e.source_handle for e in store.evidence.values()}
        data = {
            "objective": self.ctx.objective,
            "instructions": self.ctx.instructions,
            "scope": plan.get("scope"),
            "research_questions": plan.get("research_questions", []),
            "analysis": {
                k: analysis.get(k) for k in ("themes", "comparisons", "contradictions", "limitations")
            },
            "calculations": [c for c in calculations if c.get("ok")],
            "claims": [
                {
                    "handle": c["handle"],
                    "text": c["text"],
                    "type": c["claim_type"],
                    "status": c["status"],
                    "uncertainty": c.get("uncertainty"),
                    "sources": sorted(
                        {
                            store.evidence[h].source_handle
                            for h in c.get("evidence", [])
                            if h in store.evidence
                        }
                    ),
                }
                for c in claims
            ],
            "evidence": [
                {"handle": e.handle, "source": e.source_handle, "quote": e.excerpt, "statement": e.statement}
                for e in store.evidence.values()
            ],
            "sources": [
                {"handle": s.handle, "title": s.title, "published_at": s.published_at, "domain": s.domain}
                for s in store.sources.values()
                if s.handle in cited_sources
            ],
            "revision_instructions": revision_instructions,
        }
        task = "Write the research report."
        if revision_instructions:
            task += " This is a revision: address every revision instruction."
        return await self.llm.structured(
            system=SYNTHESIS_SYSTEM,
            user=envelope(task, data),
            schema=SynthesisOutput,
            purpose="synthesis",
            max_output_tokens=8000,
        )


def assemble_report(
    ctx: RunContext,
    draft: SynthesisOutput,
    *,
    plan: dict[str, Any],
    claims: list[dict[str, Any]],
    tasks: dict[str, dict[str, Any]],
    calculations: list[dict[str, Any]],
    revision_round: int,
    system_limitations: list[str],
) -> AssembledReport:
    store = ctx.store
    known = set(store.sources)
    known_urls = {s.url.rstrip("/") for s in store.sources.values()}
    invalid: list[str] = []
    removed_links: list[str] = []
    cited: list[str] = []

    def clean(text: str) -> str:
        check = validate_citations(text, known, known_urls)
        invalid.extend(check.invalid)
        removed_links.extend(check.removed_links)
        for h in check.cited:
            if h not in cited:
                cited.append(h)
        return check.text.strip()

    toc: list[dict[str, str]] = []
    parts: list[str] = [f"# {draft.title.strip()}", ""]
    if ctx.mode == "demo":
        parts += [DEMO_NOTICE, ""]

    def section(heading: str, body: str) -> None:
        if not body.strip():
            return
        toc.append({"id": _slug(heading), "heading": heading})
        parts.extend([f"## {heading}", "", body.strip(), ""])

    section("Research objective", ctx.objective)
    section("Executive summary", clean(draft.executive_summary))
    if draft.key_findings:
        section("Key findings", "\n".join(f"- {clean(f)}" for f in draft.key_findings))
    scope = plan.get("scope") or {}
    scope_lines = [f"- In scope: {s}" for s in scope.get("included", [])] + [
        f"- Out of scope: {s}" for s in scope.get("excluded", [])
    ]
    section("Research scope", "\n".join(scope_lines))

    completed = [t for t in tasks.values() if t.get("status") == "completed"]
    status_counts: dict[str, int] = {}
    for c in claims:
        status_counts[c["status"]] = status_counts.get(c["status"], 0) + 1
    models = sorted({f"{role}: {client.model_label}" for role, client in ctx.llm.items()})
    methodology = [
        f"- The objective was decomposed into {len(tasks)} research tasks; {len(completed)} completed.",
        f"- Independent tasks were researched in parallel (up to {ctx.limits.max_concurrent_workers} concurrent workers).",
        f"- {len(store.sources)} sources were retrieved and {len(store.evidence)} evidence excerpts were extracted; "
        "every excerpt was checked verbatim against its source text.",
        f"- {len(claims)} key claims were verified: "
        + (
            ", ".join(f"{n} {STATUS_LABEL.get(s, s).lower()}" for s, n in sorted(status_counts.items()))
            or "none"
        )
        + ".",
        f"- Revision rounds completed: {revision_round}.",
        "- Models by role: " + "; ".join(models) + ".",
    ]
    if ctx.mode == "demo":
        methodology.append("- Mode: demonstration (mock provider, synthetic fixture corpus).")
    section("Methodology", "\n".join(methodology))

    body_sections: list[str] = []
    for s in draft.sections:
        cleaned = clean(s.markdown)
        body_sections.append(_slug(s.heading))
        section(s.heading.strip(), cleaned)

    ok_calcs = [c for c in calculations if c.get("ok")]
    if ok_calcs:
        rows = ["| Calculation | Expression | Result |", "|---|---|---|"]
        rows += [f"| {c['label']} | `{c['expression']}` | {c['value']:g} |" for c in ok_calcs]
        section("Calculations", "Computed deterministically by the calculator tool.\n\n" + "\n".join(rows))

    if claims:
        rows = ["| Claim | Type | Verification | Sources |", "|---|---|---|---|"]
        for c in claims:
            srcs = sorted(
                {store.evidence[h].source_handle for h in c.get("verification", {}).get("valid_evidence", [])}
            )
            note = f" ({c['uncertainty']})" if c.get("uncertainty") else ""
            text = c["text"].replace("|", "\\|")
            rows.append(
                f"| {text} | {c['claim_type']} | {STATUS_LABEL.get(c['status'], c['status'])}{note} | "
                f"{', '.join(f'[{s}]' for s in srcs) or '—'} |"
            )
            for handle in srcs:
                if handle not in cited:
                    cited.append(handle)
        section("Claim verification", "\n".join(rows))

    if draft.recommendations:
        section("Recommendations", "\n".join(f"- {clean(r)}" for r in draft.recommendations))
    limitations = [clean(item) for item in draft.limitations] + system_limitations
    section(
        "Limitations and uncertainty", "\n".join(f"- {item}" for item in dict.fromkeys(limitations) if item)
    )
    if draft.open_questions:
        section("Open questions", "\n".join(f"- {clean(q)}" for q in draft.open_questions))

    def ref_key(handle: str) -> int:
        return int(handle[1:]) if handle[1:].isdigit() else 0

    refs = []
    for handle in sorted(cited, key=ref_key):
        src = store.sources[handle]
        meta = ", ".join(x for x in (src.author, src.published_at) if x)
        label = " (fixture)" if src.is_fixture else ""
        refs.append(
            f"- **[{handle}]** {src.title or src.url}{label}{' — ' + meta if meta else ''}. "
            f"<{src.url}> (retrieved {src.retrieved_at[:10]})"
        )
    section("References", "\n".join(refs) if refs else "No sources were cited.")

    markdown = "\n".join(parts).strip() + "\n"
    return AssembledReport(
        title=draft.title.strip(),
        markdown=markdown,
        structure={
            "toc": toc,
            "body_sections": body_sections,
            "cited_sources": sorted(cited, key=ref_key),
            "invalid_citations": invalid,
            "removed_links": removed_links,
            "claims": [
                {"handle": c["handle"], "status": c["status"], "importance": c["importance"]} for c in claims
            ],
            "key_findings": len(draft.key_findings),
            "has_executive_summary": bool(draft.executive_summary.strip()),
            "section_citations": {
                _slug(s.heading): bool(validate_citations(s.markdown, known, known_urls).cited)
                for s in draft.sections
            },
            "revision_round": revision_round,
            "mode": ctx.mode,
        },
    )


def build_partial_report(
    ctx: RunContext, tasks: dict[str, dict[str, Any]], limitations: list[str]
) -> AssembledReport:
    """Deterministic evidence digest used when the run stops before a report could be synthesized.

    Contains only recorded findings and verbatim quotes — no model-generated narrative.
    """
    store = ctx.store
    title = f"Partial results: {ctx.objective[:120]}"
    parts = [f"# {title}", ""]
    if ctx.mode == "demo":
        parts += [DEMO_NOTICE, ""]
    parts += [
        "> **Partial result.** The run stopped before a full report could be produced. This digest lists "
        "the evidence collected so far, verbatim, without synthesis or verification.",
        "",
    ]
    toc = []
    cited: list[str] = []
    for key, task in sorted(tasks.items()):
        lines = []
        for handle in task.get("evidence", []) or []:
            ev = store.evidence.get(handle)
            if ev is None:
                continue
            lines.append(f"- “{ev.excerpt}” [{ev.source_handle}]")
            if ev.source_handle not in cited:
                cited.append(ev.source_handle)
        if not lines:
            lines = [f"- No evidence collected (status: {task.get('status')})."]
        heading = f"{key}: {task.get('title', key)}"
        toc.append({"id": _slug(heading), "heading": heading})
        parts += [f"## {heading}", "", *lines, ""]
    parts += ["## Why the run stopped", "", *(f"- {item}" for item in limitations or ["Unknown."]), ""]
    refs = [
        f"- **[{h}]** {store.sources[h].title or store.sources[h].url}. <{store.sources[h].url}>"
        for h in cited
    ]
    parts += ["## References", "", *(refs or ["No sources."]), ""]
    return AssembledReport(
        title=title,
        markdown="\n".join(parts),
        structure={
            "toc": toc,
            "cited_sources": cited,
            "invalid_citations": [],
            "removed_links": [],
            "partial": True,
            "mode": ctx.mode,
        },
    )
