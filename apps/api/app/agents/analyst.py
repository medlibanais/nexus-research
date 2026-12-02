"""Analysis agent: combines findings into themes, comparisons, contradictions and key claims.

Numerical work is delegated to the deterministic calculator tool. Claims may only reference
evidence handles that exist; unknown handles are removed and reported.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.agents.prompts import ANALYST_SYSTEM, envelope
from app.agents.schemas import AnalysisOutput
from app.orchestration.context import RunContext
from app.tools.base import ToolError
from app.tools.calculator import CalculatorInput, CalculatorOutput


@dataclass
class AnalysisResult:
    output: dict[str, Any]
    claims: list[dict[str, Any]]
    calculations: list[dict[str, Any]]
    dropped_references: int


class AnalystAgent:
    def __init__(self, ctx: RunContext) -> None:
        self.ctx = ctx
        self.llm = ctx.llm["analyst"]
        self.toolbox = ctx.toolbox("analyst")

    async def run(self, *, plan: dict[str, Any], tasks: dict[str, dict[str, Any]]) -> AnalysisResult:
        store = self.ctx.store
        data = {
            "objective": self.ctx.objective,
            "research_questions": plan.get("research_questions", []),
            "task_results": [
                {
                    "task": key,
                    "title": t.get("title"),
                    "status": t.get("status"),
                    "summary": t.get("summary", ""),
                    "findings": t.get("findings", []),
                    "unresolved_questions": t.get("unresolved_questions", []),
                }
                for key, t in sorted(tasks.items())
            ],
            "evidence": [
                {
                    "handle": e.handle,
                    "source": e.source_handle,
                    "task": e.task_key,
                    "quote": e.excerpt,
                    "classification": e.classification,
                    "source_title": store.sources[e.source_handle].title
                    if e.source_handle in store.sources
                    else None,
                    "published_at": store.sources[e.source_handle].published_at
                    if e.source_handle in store.sources
                    else None,
                }
                for e in store.evidence.values()
            ],
        }
        out = await self.llm.structured(
            system=ANALYST_SYSTEM,
            user=envelope("Analyse the research findings.", data),
            schema=AnalysisOutput,
            purpose="analysis",
        )
        known = set(store.evidence)
        dropped = 0

        def keep(handles: list[str]) -> list[str]:
            nonlocal dropped
            valid = [h for h in dict.fromkeys(handles) if h in known]
            dropped += len(handles) - len(valid)
            return valid

        for theme in out.themes:
            theme.evidence = keep(theme.evidence)
        for comp in out.comparisons:
            for item in comp.items:
                item.evidence = keep(item.evidence)
        for con in out.contradictions:
            con.evidence = keep(con.evidence)

        calculations: list[dict[str, Any]] = []
        for calc in out.calculations:
            try:
                result = await self.toolbox.invoke(
                    "calculator",
                    CalculatorInput(label=calc.label, expression=calc.expression),
                    summary=calc.label,
                )
                assert isinstance(result, CalculatorOutput)
                calculations.append({**result.model_dump(), "evidence": keep(calc.evidence), "ok": True})
            except ToolError as exc:
                calculations.append(
                    {"label": calc.label, "expression": calc.expression, "ok": False, "error": exc.message}
                )

        claims = []
        for i, claim in enumerate(out.key_claims, start=1):
            claims.append(
                {
                    "handle": f"C{i}",
                    "text": claim.text,
                    "claim_type": claim.claim_type,
                    "importance": claim.importance,
                    "section": claim.section,
                    "evidence": keep(claim.evidence),
                }
            )
        return AnalysisResult(
            output=out.model_dump(), claims=claims, calculations=calculations, dropped_references=dropped
        )
