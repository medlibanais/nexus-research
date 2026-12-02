"""Evaluation rubric: deterministic dimensions + model-assessed dimensions -> weighted score.

Weights and the pass threshold are configurable engineering defaults, not validated measures of
truth. Hard failures (fabricated citations, unsupported critical claims, missing mandatory
sections, no evidence) override the aggregate score: a report with a hard failure never passes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

DIMENSIONS = (
    "factual_grounding",
    "research_completeness",
    "citation_quality",
    "analytical_depth",
    "source_quality",
    "clarity",
    "uncertainty_handling",
)
DETERMINISTIC_DIMENSIONS = ("factual_grounding", "citation_quality", "source_quality")


class RubricConfig(BaseModel):
    weights: dict[str, float] = Field(
        default_factory=lambda: {
            "factual_grounding": 0.25,
            "research_completeness": 0.20,
            "citation_quality": 0.20,
            "analytical_depth": 0.15,
            "source_quality": 0.10,
            "clarity": 0.05,
            "uncertainty_handling": 0.05,
        }
    )
    pass_threshold: float = Field(default=80.0, ge=0, le=100)

    @model_validator(mode="after")
    def _check(self) -> RubricConfig:
        if set(self.weights) != set(DIMENSIONS):
            raise ValueError(f"weights must cover exactly: {', '.join(DIMENSIONS)}")
        if abs(sum(self.weights.values()) - 1.0) > 1e-6:
            raise ValueError("weights must sum to 1.0")
        return self


@dataclass
class DeterministicReport:
    checks: dict[str, Any]
    scores: dict[str, float]
    hard_failures: list[str] = field(default_factory=list)


def deterministic_evaluation(
    *,
    structure: dict[str, Any],
    claims: list[dict[str, Any]],
    sources: dict[str, dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
    tasks: dict[str, dict[str, Any]],
    usage: dict[str, Any],
    limits: dict[str, Any],
) -> DeterministicReport:
    hard: list[str] = []
    checks: dict[str, Any] = {}

    # Citation validity and coverage.
    invalid = list(structure.get("invalid_citations", [])) + list(structure.get("removed_links", []))
    cited = structure.get("cited_sources", [])
    checks["invalid_citations"] = invalid
    checks["cited_sources"] = len(cited)
    if invalid:
        hard.append(f"fabricated or invalid citations in draft: {', '.join(map(str, invalid[:5]))}")
    section_cites: dict[str, bool] = structure.get("section_citations", {})
    uncited = [s for s, has in section_cites.items() if not has]
    checks["sections_without_citations"] = uncited
    coverage = (sum(section_cites.values()) / len(section_cites)) if section_cites else 0.0
    validity = len(cited) / (len(cited) + len(invalid)) if (cited or invalid) else 0.0
    citation_quality = 100 * (0.6 * validity + 0.4 * coverage)

    # Mandatory sections.
    if not structure.get("has_executive_summary"):
        hard.append("missing executive summary")
    if not cited:
        hard.append("report cites no sources")

    # Claim grounding.
    factual = [c for c in claims if c.get("claim_type") in {"fact", "estimate"}] or claims
    weights = {"supported": 1.0, "partially_supported": 0.5}
    grounding = 100 * sum(weights.get(c["status"], 0.0) for c in factual) / len(factual) if factual else 0.0
    critical_bad = [
        c["handle"]
        for c in claims
        if c.get("importance") == "critical"
        and c["status"] in {"contradicted", "insufficient_evidence", "unverified"}
    ]
    checks["unresolved_critical_claims"] = critical_bad
    if critical_bad:
        hard.append(f"critical claims lack support: {', '.join(critical_bad)}")
    checks["claim_status_counts"] = {
        s: sum(1 for c in claims if c["status"] == s)
        for s in ("supported", "partially_supported", "contradicted", "insufficient_evidence", "unverified")
    }

    # Source quality & duplicates.
    cited_records = [sources[h] for h in cited if h in sources]
    fps = [s.get("fingerprint") for s in sources.values()]
    checks["duplicate_sources"] = len(fps) - len(set(fps))
    domains = {s.get("domain") for s in cited_records}
    mean_quality = (
        sum(float(s.get("quality", {}).get("score", 0.5)) for s in cited_records) / len(cited_records)
        if cited_records
        else 0.0
    )
    diversity_bonus = min(10.0, 2.5 * max(0, len(domains) - 1))
    source_quality = min(100.0, 100 * mean_quality + diversity_bonus)

    # Evidence provenance integrity.
    orphan = [
        h for h, e in evidence.items() if e.get("source_handle") not in sources or not e.get("quote_verified")
    ]
    checks["evidence_provenance_violations"] = orphan
    if orphan:
        hard.append(f"evidence without verified provenance: {', '.join(orphan[:5])}")

    # Task completion and resource limits.
    statuses = [t.get("status") for t in tasks.values()]
    checks["task_completion"] = {s: statuses.count(s) for s in sorted(set(statuses), key=str)}
    checks["task_completion_ratio"] = (
        round(statuses.count("completed") / len(statuses), 3) if statuses else 0.0
    )
    violations = []
    if usage.get("model_calls", 0) > limits.get("max_model_calls", float("inf")):
        violations.append("model_calls")
    if usage.get("search_requests", 0) > limits.get("max_search_requests", float("inf")):
        violations.append("search_requests")
    checks["resource_limit_violations"] = violations
    if violations:
        hard.append(f"resource limits exceeded: {', '.join(violations)}")

    return DeterministicReport(
        checks=checks,
        scores={
            "factual_grounding": round(grounding, 1),
            "citation_quality": round(citation_quality, 1),
            "source_quality": round(source_quality, 1),
        },
        hard_failures=hard,
    )


Decision = Literal["pass", "revise", "fail"]


def aggregate(scores: dict[str, float], config: RubricConfig) -> float:
    missing = set(DIMENSIONS) - set(scores)
    if missing:
        raise ValueError(f"missing dimension scores: {', '.join(sorted(missing))}")
    return round(sum(config.weights[d] * max(0.0, min(100.0, scores[d])) for d in DIMENSIONS), 1)


def decide(overall: float, hard_failures: list[str], config: RubricConfig, *, can_revise: bool) -> Decision:
    if overall >= config.pass_threshold and not hard_failures:
        return "pass"
    return "revise" if can_revise else "fail"
