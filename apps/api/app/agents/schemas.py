"""Structured output contracts for every agent. These are the only shapes agents exchange."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

TASK_KEY_PATTERN = r"^[A-Z][A-Za-z0-9_-]{0,15}$"
PLAN_TOOLS = ("web_search", "fetch_page", "calculator")

Confidence = Literal["high", "medium", "low"]
EvidenceClass = Literal["fact", "statistic", "opinion", "estimate", "definition", "claim_by_source"]
ClaimType = Literal["fact", "inference", "estimate", "opinion", "recommendation"]
VerificationStatus = Literal[
    "supported", "partially_supported", "contradicted", "insufficient_evidence", "unverified"
]


# --------------------------------------------------------------------------- planner
class PlannedTask(BaseModel):
    id: str = Field(pattern=TASK_KEY_PATTERN, description="Short unique id such as T1")
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(max_length=1000)
    questions: list[str] = Field(min_length=1, max_length=5)
    depends_on: list[str] = Field(default_factory=list, max_length=8)
    priority: int = Field(default=2, ge=1, le=3, description="1 = highest")
    required_evidence: list[str] = Field(default_factory=list, max_length=6)
    suggested_tools: list[str] = Field(default_factory=lambda: ["web_search", "fetch_page"])
    deliverable: str = Field(default="", max_length=300)
    completion_criteria: list[str] = Field(default_factory=list, max_length=5)
    estimated_searches: int = Field(default=2, ge=0, le=10)


class ResearchScope(BaseModel):
    included: list[str] = Field(default_factory=list, max_length=10)
    excluded: list[str] = Field(default_factory=list, max_length=10)


class ResearchPlan(BaseModel):
    objective: str = Field(min_length=5, max_length=2000)
    scope: ResearchScope = Field(default_factory=ResearchScope)
    research_questions: list[str] = Field(min_length=1, max_length=12)
    constraints: list[str] = Field(default_factory=list, max_length=10)
    tasks: list[PlannedTask] = Field(min_length=1, max_length=20)
    expected_deliverables: list[str] = Field(default_factory=list, max_length=10)
    completion_criteria: list[str] = Field(default_factory=list, max_length=10)
    estimated_model_calls: int | None = Field(default=None, ge=0)


# --------------------------------------------------------------------------- research worker
class SearchQueries(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=4)
    rationale: str = Field(default="", max_length=300)


class ExtractedEvidence(BaseModel):
    source: str = Field(description="Source handle, e.g. S3")
    quote: str = Field(min_length=12, max_length=800, description="Verbatim excerpt copied from the source")
    classification: EvidenceClass = "fact"


class Finding(BaseModel):
    statement: str = Field(min_length=5, max_length=600)
    evidence: list[ExtractedEvidence] = Field(default_factory=list, max_length=6)
    confidence: Confidence = "medium"
    is_opinion: bool = False


class WorkerFindings(BaseModel):
    summary: str = Field(max_length=1500)
    findings: list[Finding] = Field(default_factory=list, max_length=15)
    unresolved_questions: list[str] = Field(default_factory=list, max_length=8)
    decision_summary: str = Field(
        default="", max_length=400, description="One or two sentences on what was done"
    )


# --------------------------------------------------------------------------- analysis
class Theme(BaseModel):
    title: str = Field(max_length=200)
    summary: str = Field(max_length=1500)
    evidence: list[str] = Field(default_factory=list, description="Evidence handles, e.g. E4")


class ComparisonItem(BaseModel):
    label: str = Field(max_length=120)
    assessment: str = Field(max_length=500)
    evidence: list[str] = Field(default_factory=list)


class Comparison(BaseModel):
    dimension: str = Field(max_length=120)
    items: list[ComparisonItem] = Field(default_factory=list, max_length=8)


class Contradiction(BaseModel):
    description: str = Field(max_length=600)
    evidence: list[str] = Field(default_factory=list)


class CalculationRequest(BaseModel):
    label: str = Field(max_length=120)
    expression: str = Field(max_length=200)
    evidence: list[str] = Field(default_factory=list)


class KeyClaim(BaseModel):
    text: str = Field(min_length=5, max_length=600)
    claim_type: ClaimType = "fact"
    importance: Literal["critical", "normal"] = "normal"
    evidence: list[str] = Field(default_factory=list, max_length=8)
    section: str | None = Field(default=None, max_length=120)


class AnalysisOutput(BaseModel):
    themes: list[Theme] = Field(default_factory=list, max_length=12)
    comparisons: list[Comparison] = Field(default_factory=list, max_length=6)
    contradictions: list[Contradiction] = Field(default_factory=list, max_length=8)
    calculations: list[CalculationRequest] = Field(default_factory=list, max_length=6)
    key_claims: list[KeyClaim] = Field(default_factory=list, max_length=25)
    limitations: list[str] = Field(default_factory=list, max_length=10)
    decision_summary: str = Field(default="", max_length=400)


# --------------------------------------------------------------------------- verification
class ClaimAssessment(BaseModel):
    claim: str = Field(description="Claim handle, e.g. C2")
    status: Literal["supported", "partially_supported", "contradicted", "insufficient_evidence"]
    rationale: str = Field(max_length=400)
    contradicting_evidence: list[str] = Field(default_factory=list)


class ResearchRecommendation(BaseModel):
    question: str = Field(max_length=300)
    reason: str = Field(max_length=300)


class VerificationOutput(BaseModel):
    assessments: list[ClaimAssessment] = Field(default_factory=list)
    recommended_research: list[ResearchRecommendation] = Field(default_factory=list, max_length=5)


# --------------------------------------------------------------------------- synthesis
class ReportSection(BaseModel):
    heading: str = Field(min_length=2, max_length=150)
    markdown: str = Field(max_length=12000, description="Body text with inline citations like [S1]")


class SynthesisOutput(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    executive_summary: str = Field(max_length=3000)
    key_findings: list[str] = Field(default_factory=list, max_length=12)
    sections: list[ReportSection] = Field(min_length=1, max_length=12)
    recommendations: list[str] = Field(default_factory=list, max_length=10)
    limitations: list[str] = Field(default_factory=list, max_length=12)
    open_questions: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("sections")
    @classmethod
    def _unique_headings(cls, v: list[ReportSection]) -> list[ReportSection]:
        seen: set[str] = set()
        for s in v:
            key = s.heading.strip().lower()
            if key in seen:
                raise ValueError(f"duplicate section heading: {s.heading}")
            seen.add(key)
        return v


# --------------------------------------------------------------------------- judge
class QualitativeScores(BaseModel):
    """Model-assessed dimensions (0-100). Grounding/citation/source dimensions are deterministic."""

    research_completeness: int = Field(ge=0, le=100)
    analytical_depth: int = Field(ge=0, le=100)
    clarity: int = Field(ge=0, le=100)
    uncertainty_handling: int = Field(ge=0, le=100)


class RevisionRequest(BaseModel):
    target: Literal["research", "synthesis"]
    instruction: str = Field(max_length=400)
    question: str | None = Field(
        default=None, max_length=300, description="For research: what to investigate"
    )


class JudgeOutput(BaseModel):
    scores: QualitativeScores
    rationales: dict[str, str] = Field(default_factory=dict, description="One short sentence per dimension")
    deficiencies: list[str] = Field(default_factory=list, max_length=10)
    unsupported_claims: list[str] = Field(default_factory=list, description="Claim handles")
    missing_requirements: list[str] = Field(default_factory=list, max_length=10)
    revision_requests: list[RevisionRequest] = Field(default_factory=list, max_length=5)
