"""Judge agent: evaluates the *draft report* (not raw findings) and requests targeted revisions."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from app.agents.prompts import JUDGE_SYSTEM, envelope
from app.agents.schemas import JudgeOutput
from app.evaluation.rubric import RubricConfig, aggregate, decide, deterministic_evaluation
from app.orchestration.context import RunContext


@dataclass
class Verdict:
    overall: float
    decision: str
    dimension_scores: dict[str, float]
    rationales: dict[str, str]
    hard_failures: list[str]
    deficiencies: list[str]
    unsupported_claims: list[str]
    missing_requirements: list[str]
    revision_requests: list[dict[str, Any]]
    deterministic_checks: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class JudgeAgent:
    def __init__(self, ctx: RunContext, rubric: RubricConfig | None = None) -> None:
        self.ctx = ctx
        self.llm = ctx.llm["judge"]
        self.rubric = rubric or RubricConfig()

    async def run(
        self,
        *,
        report_markdown: str,
        structure: dict[str, Any],
        plan: dict[str, Any],
        claims: list[dict[str, Any]],
        tasks: dict[str, dict[str, Any]],
        can_revise: bool,
    ) -> Verdict:
        store = self.ctx.store
        det = deterministic_evaluation(
            structure=structure,
            claims=claims,
            sources={
                h: {"domain": s.domain, "quality": s.quality, "fingerprint": s.fingerprint}
                for h, s in store.sources.items()
            },
            evidence={
                h: {"source_handle": e.source_handle, "quote_verified": e.quote_verified}
                for h, e in store.evidence.items()
            },
            tasks=tasks,
            usage=self.ctx.budget.snapshot(),
            limits=self.ctx.limits.model_dump(),
        )
        data = {
            "objective": self.ctx.objective,
            "research_questions": plan.get("research_questions", []),
            "planned_tasks": [
                {"id": t.get("id", k), "title": t.get("title"), "status": t.get("status")}
                for k, t in tasks.items()
            ],
            "report_markdown": report_markdown,
            "claims": [
                {
                    "handle": c["handle"],
                    "text": c["text"],
                    "status": c["status"],
                    "importance": c["importance"],
                }
                for c in claims
            ],
            "automated_checks": det.checks,
        }
        out = await self.llm.structured(
            system=JUDGE_SYSTEM,
            user=envelope("Evaluate this draft research report.", data),
            schema=JudgeOutput,
            purpose="judge",
        )
        qualitative = out.scores.model_dump()
        # Blend model-judged completeness with the measured task completion ratio.
        qualitative["research_completeness"] = round(
            0.5 * qualitative["research_completeness"]
            + 50 * float(det.checks.get("task_completion_ratio", 0.0)),
            1,
        )
        scores = {**det.scores, **{k: float(v) for k, v in qualitative.items()}}
        overall = aggregate(scores, self.rubric)
        decision = decide(overall, det.hard_failures, self.rubric, can_revise=can_revise)
        known_claims = {c["handle"] for c in claims}
        return Verdict(
            overall=overall,
            decision=decision,
            dimension_scores=scores,
            rationales=out.rationales,
            hard_failures=det.hard_failures,
            deficiencies=out.deficiencies,
            unsupported_claims=[h for h in out.unsupported_claims if h in known_claims],
            missing_requirements=out.missing_requirements,
            revision_requests=[r.model_dump() for r in out.revision_requests],
            deterministic_checks=det.checks,
        )
