"""Verification agent: claim-level verification combining deterministic checks and model judgement.

Deterministic layer (authoritative): evidence handles must exist, quotes must be verified against
retrieved text, sources must have been retrieved successfully; independent corroboration (distinct
domains) and recency are measured. The model only assesses whether verified quotes support the
claim wording. A claim with no valid evidence can never be "supported", whatever the model says.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.agents.prompts import VERIFIER_SYSTEM, envelope
from app.agents.schemas import VerificationOutput
from app.orchestration.context import RunContext

STATUS_RANK = {
    "supported": 3,
    "partially_supported": 2,
    "insufficient_evidence": 1,
    "unverified": 0,
    "contradicted": -1,
}


@dataclass
class VerificationResult:
    claims: list[dict[str, Any]]
    recommended_research: list[dict[str, str]]
    summary: dict[str, int]


def deterministic_checks(claim: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    store = ctx.store
    valid = []
    problems = []
    for handle in claim.get("evidence", []):
        ev = store.evidence.get(handle)
        if ev is None:
            problems.append(f"{handle}: unknown evidence")
            continue
        src = store.sources.get(ev.source_handle)
        if src is None or src.retrieval_status != "ok":
            problems.append(f"{handle}: source not retrieved")
            continue
        if not ev.quote_verified:
            problems.append(f"{handle}: quote not found in source")
            continue
        valid.append(handle)
    domains = sorted({store.sources[store.evidence[h].source_handle].domain for h in valid})
    now = datetime.now(UTC)
    ages = []
    for h in valid:
        published = store.sources[store.evidence[h].source_handle].published_at
        if published:
            with contextlib.suppress(ValueError):
                ages.append((now - datetime.fromisoformat(published[:10]).replace(tzinfo=UTC)).days / 365.25)
    return {
        "valid_evidence": valid,
        "problems": problems,
        "independent_sources": len(domains),
        "domains": domains,
        "newest_source_age_years": round(min(ages), 1) if ages else None,
    }


class VerifierAgent:
    def __init__(self, ctx: RunContext) -> None:
        self.ctx = ctx
        self.llm = ctx.llm["verifier"]

    async def run(self, claims: list[dict[str, Any]]) -> VerificationResult:
        store = self.ctx.store
        checks = {c["handle"]: deterministic_checks(c, self.ctx) for c in claims}
        to_assess = [c for c in claims if checks[c["handle"]]["valid_evidence"]]
        assessments: dict[str, Any] = {}
        recommended: list[dict[str, str]] = []
        if to_assess:
            data = {
                "objective": self.ctx.objective,
                "claims": [
                    {
                        "handle": c["handle"],
                        "text": c["text"],
                        "type": c["claim_type"],
                        "importance": c["importance"],
                        "evidence": [
                            {
                                "handle": h,
                                "quote": store.evidence[h].excerpt,
                                "source": store.evidence[h].source_handle,
                                "published_at": store.sources[store.evidence[h].source_handle].published_at,
                            }
                            for h in checks[c["handle"]]["valid_evidence"]
                        ],
                    }
                    for c in to_assess
                ],
            }
            out = await self.llm.structured(
                system=VERIFIER_SYSTEM,
                user=envelope("Verify each claim against its evidence.", data),
                schema=VerificationOutput,
                purpose="verification",
            )
            assessments = {a.claim: a for a in out.assessments}
            recommended = [r.model_dump() for r in out.recommended_research]

        result_claims = []
        summary: dict[str, int] = {}
        for claim in claims:
            det = checks[claim["handle"]]
            assessment = assessments.get(claim["handle"])
            if not det["valid_evidence"]:
                status = (
                    "insufficient_evidence"
                    if claim.get("evidence") or claim["claim_type"] == "fact"
                    else "unverified"
                )
                rationale = "No verified evidence supports this claim." + (
                    f" Problems: {'; '.join(det['problems'][:3])}" if det["problems"] else ""
                )
            elif assessment is None:
                status, rationale = "unverified", "The verifier did not assess this claim."
            else:
                status, rationale = assessment.status, assessment.rationale
            uncertainty = []
            if status == "supported" and det["independent_sources"] < 2:
                uncertainty.append("single source; not independently corroborated")
            if det["newest_source_age_years"] is not None and det["newest_source_age_years"] > 3:
                uncertainty.append("supporting sources may be outdated")
            contradicting = [
                h for h in (assessment.contradicting_evidence if assessment else []) if h in store.evidence
            ]
            result_claims.append(
                {
                    **claim,
                    "status": status,
                    "rationale": rationale,
                    "uncertainty": "; ".join(uncertainty) or None,
                    "contradicting_evidence": contradicting,
                    "verification": {**det, "model_status": assessment.status if assessment else None},
                }
            )
            summary[status] = summary.get(status, 0) + 1
        return VerificationResult(result_claims, recommended, summary)


def evidence_statuses(claims: list[dict[str, Any]]) -> dict[str, str]:
    """Best verification status of the claims each evidence item supports."""
    best: dict[str, str] = {}
    for claim in claims:
        for handle in claim.get("verification", {}).get("valid_evidence", []):
            current = best.get(handle)
            if current is None or STATUS_RANK[claim["status"]] > STATUS_RANK[current]:
                best[handle] = claim["status"]
    return best
