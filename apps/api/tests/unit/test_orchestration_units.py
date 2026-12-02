"""Unit tests: plan/DAG validation, scheduling, lifecycle, budgets, citations, rubric, calculator."""

from __future__ import annotations

import pytest

from app.agents.schemas import PlannedTask, ResearchPlan
from app.evaluation.rubric import RubricConfig, aggregate, decide, deterministic_evaluation
from app.evidence.citations import validate_citations
from app.orchestration.budget import DEPTH_PRESETS, BudgetExceeded, RunBudget
from app.orchestration.graph import merge_tasks
from app.orchestration.lifecycle import InvalidTransition, check_run_transition, check_task_transition
from app.orchestration.task_graph import (
    PlanValidationError,
    find_cycle,
    schedule,
    topological_levels,
    validate_plan,
)
from app.providers.client import CallRecord
from app.tools.calculator import CalculationError, evaluate


def _plan(*tasks: tuple[str, list[str]], tools: list[str] | None = None) -> ResearchPlan:
    return ResearchPlan(
        objective="Test objective",
        research_questions=["q"],
        tasks=[
            PlannedTask(
                id=i,
                title=f"Task {i}",
                description="d",
                questions=["q"],
                depends_on=d,
                suggested_tools=tools or ["web_search"],
            )
            for i, d in tasks
        ],
    )


# ---------------------------------------------------------------- task graph
def test_valid_plan_passes() -> None:
    validate_plan(_plan(("T1", []), ("T2", []), ("T3", ["T1", "T2"])), max_tasks=5)


@pytest.mark.parametrize(
    "plan,fragment",
    [
        (_plan(("T1", ["T2"]), ("T2", ["T1"])), "cyclic"),
        (_plan(("T1", []), ("T1", [])), "duplicate"),
        (_plan(("T1", ["T9"])), "unknown"),
        (_plan(("T1", ["T1"])), "itself"),
        (_plan(("T1", []), tools=["shell"]), "unavailable tools"),
    ],
)
def test_invalid_plans_rejected(plan: ResearchPlan, fragment: str) -> None:
    with pytest.raises(PlanValidationError) as exc:
        validate_plan(plan, max_tasks=5)
    assert fragment in str(exc.value)


def test_too_many_tasks_rejected() -> None:
    with pytest.raises(PlanValidationError):
        validate_plan(_plan(*[(f"T{i}", []) for i in range(1, 7)]), max_tasks=5)


def test_find_cycle_and_levels() -> None:
    assert find_cycle({"A": ["B"], "B": ["C"], "C": ["A"]}) is not None
    assert find_cycle({"A": [], "B": ["A"]}) is None
    assert topological_levels({"T1": [], "T2": [], "T3": ["T1"], "T4": ["T3", "T2"]}) == [
        ["T1", "T2"],
        ["T3"],
        ["T4"],
    ]


def test_schedule_ready_blocked_finished() -> None:
    deps = {"T1": [], "T2": [], "T3": ["T1", "T2"], "T4": ["T2"]}
    d = schedule({"T1": "pending", "T2": "pending", "T3": "pending", "T4": "pending"}, deps, {"T2": 1})
    assert d.ready == ["T2", "T1"]  # priority ordering
    d = schedule({"T1": "completed", "T2": "failed", "T3": "pending", "T4": "pending"}, deps, {})
    assert d.ready == [] and set(d.blocked) == {"T3", "T4"}
    d = schedule({"T1": "completed", "T2": "completed", "T3": "completed", "T4": "skipped"}, deps, {})
    assert d.finished


def test_parallel_state_reducer_merges_without_overwrite() -> None:
    left = {"T1": {"status": "running", "title": "a"}, "T2": {"status": "running"}}
    merged = merge_tasks(
        merge_tasks(left, {"T1": {"status": "completed", "findings": [1]}}), {"T2": {"status": "failed"}}
    )
    assert merged["T1"] == {"status": "completed", "title": "a", "findings": [1]}
    assert merged["T2"]["status"] == "failed"


# ---------------------------------------------------------------- lifecycle
def test_run_transitions() -> None:
    check_run_transition("queued", "planning")
    check_run_transition("evaluating", "revising")
    check_run_transition("revising", "researching")
    with pytest.raises(InvalidTransition):
        check_run_transition("completed", "researching")
    with pytest.raises(InvalidTransition):
        check_run_transition("planning", "evaluating")


def test_task_transitions() -> None:
    check_task_transition("pending", "running")
    check_task_transition("failed", "pending")
    with pytest.raises(InvalidTransition):
        check_task_transition("completed", "running")


# ---------------------------------------------------------------- budget
def _record(i: int | None = 10, o: int | None = 5, cost: float | None = None) -> CallRecord:
    return CallRecord("analyst", "p", "mock", "m", i, o, 1, cost, success=True, fallback_used=False)


def test_model_call_budget_enforced_before_call() -> None:
    limits = DEPTH_PRESETS["quick"].model_copy(update={"max_model_calls": 5})
    b = RunBudget(limits)
    for _ in range(5):
        b.reserve_model_call("analyst")
    with pytest.raises(BudgetExceeded):
        b.reserve_model_call("analyst")


def test_research_share_reserves_calls_for_later_phases() -> None:
    limits = DEPTH_PRESETS["quick"].model_copy(update={"max_model_calls": 10, "research_call_share": 0.5})
    b = RunBudget(limits)
    for _ in range(5):
        b.reserve_model_call("researcher")
    with pytest.raises(BudgetExceeded):
        b.reserve_model_call("researcher")
    b.reserve_model_call("synthesizer")  # later phases still have headroom


def test_search_and_token_and_cost_limits() -> None:
    limits = DEPTH_PRESETS["quick"].model_copy(
        update={"max_search_requests": 1, "max_total_tokens": 10_000, "max_estimated_cost_usd": 0.01}
    )
    b = RunBudget(limits)
    b.gate_tool("web_search")
    with pytest.raises(BudgetExceeded):
        b.gate_tool("web_search")
    b.record_usage(_record(9_000, 1_000, 0.02))
    with pytest.raises(BudgetExceeded):
        b.reserve_model_call("analyst")


def test_unknown_usage_reported_as_unknown_not_zero() -> None:
    b = RunBudget(DEPTH_PRESETS["quick"])
    b.reserve_model_call("analyst")
    b.record_usage(_record(None, None, None))
    snap = b.snapshot()
    assert snap["tokens_complete"] is False and snap["cost_usd"] is None


def test_resumed_budget_keeps_prior_usage_and_time() -> None:
    b = RunBudget(DEPTH_PRESETS["quick"], prior_usage={"model_calls": 7, "elapsed_seconds": 100.0})
    assert b.model_calls == 7 and b.elapsed() >= 100


# ---------------------------------------------------------------- citations
def test_unknown_citations_stripped_and_reported() -> None:
    check = validate_citations("Fact one [S1]. Fact two [S1, S9]. Fact three [S9]. See [3].", {"S1"}, set())
    assert check.cited == ["S1"]
    assert "S9" in check.invalid and "[3]" in check.invalid
    assert "[S9]" not in check.text and "S9" not in check.text and "[S1]" in check.text


def test_links_to_unretrieved_urls_removed() -> None:
    check = validate_citations(
        "See [paper](https://fake.example/x) and [real](https://ok.example/a).",
        set(),
        {"https://ok.example/a"},
    )
    assert "https://fake.example/x" not in check.text and "[real](https://ok.example/a)" in check.text
    assert check.removed_links == ["https://fake.example/x"]


# ---------------------------------------------------------------- rubric
def test_rubric_weights_must_sum_to_one() -> None:
    with pytest.raises(ValueError):
        RubricConfig(weights={**RubricConfig().weights, "clarity": 0.5})


def test_aggregate_is_deterministic_weighted_sum() -> None:
    scores = dict.fromkeys(RubricConfig().weights, 80.0)
    assert aggregate(scores, RubricConfig()) == 80.0
    scores["factual_grounding"] = 100.0
    assert aggregate(scores, RubricConfig()) == 85.0


def test_hard_failure_overrides_high_score() -> None:
    assert decide(95.0, ["fabricated citation"], RubricConfig(), can_revise=False) == "fail"
    assert decide(95.0, ["fabricated citation"], RubricConfig(), can_revise=True) == "revise"
    assert decide(85.0, [], RubricConfig(), can_revise=True) == "pass"
    assert decide(70.0, [], RubricConfig(), can_revise=True) == "revise"


def test_deterministic_evaluation_detects_problems() -> None:
    det = deterministic_evaluation(
        structure={
            "invalid_citations": ["S9"],
            "removed_links": [],
            "cited_sources": ["S1"],
            "section_citations": {"a": True, "b": False},
            "has_executive_summary": True,
        },
        claims=[
            {"handle": "C1", "status": "supported", "importance": "critical", "claim_type": "fact"},
            {
                "handle": "C2",
                "status": "insufficient_evidence",
                "importance": "critical",
                "claim_type": "fact",
            },
        ],
        sources={"S1": {"domain": "a.com", "quality": {"score": 0.8}, "fingerprint": "x"}},
        evidence={
            "E1": {"source_handle": "S1", "quote_verified": True},
            "E2": {"source_handle": "S7", "quote_verified": True},
        },
        tasks={"T1": {"status": "completed"}, "T2": {"status": "failed"}},
        usage={"model_calls": 3, "search_requests": 1},
        limits={"max_model_calls": 10, "max_search_requests": 5},
    )
    joined = " ".join(det.hard_failures)
    assert "fabricated" in joined and "C2" in joined and "E2" in joined
    assert det.scores["factual_grounding"] == 50.0
    assert det.checks["sections_without_citations"] == ["b"]
    assert det.checks["task_completion_ratio"] == 0.5


# ---------------------------------------------------------------- calculator
@pytest.mark.parametrize(
    "expr,value",
    [("2+3*4", 14), ("(16-7)/7*100", 128.571428), ("round(2.567, 2)", 2.57), ("2^3", 8), ("max(3, 9, 4)", 9)],
)
def test_calculator(expr: str, value: float) -> None:
    assert evaluate(expr) == pytest.approx(value, rel=1e-5)


@pytest.mark.parametrize(
    "expr", ["__import__('os').system('x')", "a+1", "1/0", "9**999", "open('f')", "().__class__"]
)
def test_calculator_rejects_unsafe_or_invalid(expr: str) -> None:
    with pytest.raises(CalculationError):
        evaluate(expr)
