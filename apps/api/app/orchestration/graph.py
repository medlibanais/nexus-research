"""The research workflow as an explicit LangGraph state machine.

    START ─► plan ─► schedule ─┬─► research_task xN (parallel, via Send) ─► schedule  (dependency waves)
          └─(resumed)──────────┘└─► analyze ─► verify ─► synthesize ─► evaluate ─┬─► finalize ─► END
                                       ▲                       ▲                └─► revise ─┬─► schedule
                                       └───────────────────────┴───────────────────────────┴─► synthesize

Nodes persist their results as they go (application-level checkpointing, see ADR-0005), so a
recovered run resumes from the last completed task rather than starting over. Conditional edges
implement dependency scheduling, bounded revision loops and graceful stops on budget exhaustion.
"""

from __future__ import annotations

import operator
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Send

from app.agents.analyst import AnalystAgent
from app.agents.judge import JudgeAgent
from app.agents.planner import PlannerAgent
from app.agents.researcher import NoUsableSources, ResearchWorker
from app.agents.synthesizer import SynthesizerAgent, assemble_report, build_partial_report
from app.agents.verifier import VerifierAgent, evidence_statuses
from app.orchestration.budget import BudgetExceeded
from app.orchestration.context import RunCancelled, RunContext
from app.orchestration.events import EventType
from app.orchestration.lifecycle import RunStatus, TaskStatus
from app.orchestration.task_graph import PlanValidationError, schedule, topological_levels, validate_plan
from app.providers.base import ErrorKind, ProviderError

MAX_REVISION_TASKS_PER_ROUND = 3


class WorkflowFailure(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------------- state
def merge_dicts(left: dict[str, Any] | None, right: dict[str, Any] | None) -> dict[str, Any]:
    return {**(left or {}), **(right or {})}


def merge_tasks(
    left: dict[str, dict[str, Any]] | None, right: dict[str, dict[str, Any]] | None
) -> dict[str, dict[str, Any]]:
    """Field-level merge per task key. Parallel workers each write only their own key."""
    out = dict(left or {})
    for key, update in (right or {}).items():
        out[key] = {**out.get(key, {}), **update}
    return out


class WorkflowState(TypedDict, total=False):
    run_id: str
    plan: dict[str, Any] | None
    tasks: Annotated[dict[str, dict[str, Any]], merge_tasks]
    sources: Annotated[dict[str, dict[str, Any]], merge_dicts]
    evidence: Annotated[dict[str, dict[str, Any]], merge_dicts]
    ready: list[str]
    analysis: dict[str, Any] | None
    calculations: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    recommended_research: list[dict[str, str]]
    report: dict[str, Any] | None
    evaluations: Annotated[list[dict[str, Any]], operator.add]
    last_decision: str | None
    revision_round: int
    revision_instructions: list[str]
    revision_history: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[dict[str, Any]], operator.add]
    limitations: Annotated[list[str], operator.add]
    stop_reason: str | None
    outcome: str | None
    # Payload of a Send() to the research_task node.
    task_key: str
    task_spec: dict[str, Any]


Rt = Runtime[RunContext]


# ---------------------------------------------------------------------------------- helpers
async def _phase(ctx: RunContext, status: RunStatus) -> None:
    run = await ctx.repo.load_run()
    if run.status != status.value:
        await ctx.repo.set_status(status.value)
        await ctx.events.emit(EventType.PHASE_CHANGED, {"phase": status.value})


async def _usage(ctx: RunContext) -> None:
    snapshot = ctx.budget.snapshot()
    await ctx.repo.update_run(usage=snapshot)
    await ctx.events.emit(EventType.USAGE_UPDATED, snapshot)


async def _budget_stop(ctx: RunContext, exc: BudgetExceeded, where: str) -> dict[str, Any]:
    msg = f"Stopped during {where}: {exc.message}."
    await ctx.events.emit(
        EventType.BUDGET_EXHAUSTED, {"limit": exc.limit, "phase": where, "message": exc.message}
    )
    return {"stop_reason": f"budget:{exc.limit}", "limitations": [msg]}


def _task_view(spec: dict[str, Any], status: str = TaskStatus.PENDING.value, **extra: Any) -> dict[str, Any]:
    return {
        "id": spec["id"],
        "title": spec["title"],
        "depends_on": spec.get("depends_on", []),
        "priority": spec.get("priority", 2),
        "spec": spec,
        "status": status,
        **extra,
    }


def _fatal(err: ProviderError) -> bool:
    return err.kind in {ErrorKind.AUTHENTICATION, ErrorKind.INVALID_CONFIG, ErrorKind.UNSUPPORTED}


# ---------------------------------------------------------------------------------- nodes
async def plan_node(state: WorkflowState, runtime: Rt) -> dict[str, Any]:
    ctx = runtime.context
    ctx.check_cancelled()
    await _phase(ctx, RunStatus.PLANNING)
    try:
        plan, rejected = await PlannerAgent(ctx.llm["planner"]).run(
            objective=ctx.objective,
            instructions=ctx.instructions,
            preferences=ctx.preferences,
            limits=ctx.limits,
        )
    except PlanValidationError as exc:
        await ctx.events.emit(EventType.PLAN_REJECTED, {"problems": exc.problems})
        raise WorkflowFailure(
            "invalid_plan", "The planner could not produce a valid plan: " + "; ".join(exc.problems)
        ) from exc
    if rejected:
        await ctx.events.emit(EventType.PLAN_REJECTED, {"problems": rejected, "recovered": True})
    plan_dict = plan.model_dump()
    tasks = [t.model_dump() for t in plan.tasks]
    await ctx.repo.save_plan(plan_dict)
    await ctx.repo.create_tasks(tasks, origin="plan", revision_round=0)
    levels = topological_levels({t["id"]: t["depends_on"] for t in tasks})
    await ctx.events.emit(
        EventType.PLAN_GENERATED,
        {
            "objective": plan.objective,
            "research_questions": plan.research_questions,
            "scope": plan.scope.model_dump(),
            "tasks": [
                {"id": t["id"], "title": t["title"], "depends_on": t["depends_on"], "priority": t["priority"]}
                for t in tasks
            ],
            "levels": levels,
        },
    )
    await _usage(ctx)
    return {"plan": plan_dict, "tasks": {t["id"]: _task_view(t, origin="plan") for t in tasks}}


async def schedule_node(state: WorkflowState, runtime: Rt) -> dict[str, Any]:
    ctx = runtime.context
    ctx.check_cancelled()
    await _phase(ctx, RunStatus.RESEARCHING)
    tasks = state.get("tasks", {})
    statuses = {k: t["status"] for k, t in tasks.items()}
    deps = {k: list(t.get("depends_on", [])) for k, t in tasks.items()}
    decision = schedule(statuses, deps, {k: int(t.get("priority", 2)) for k, t in tasks.items()})
    updates: dict[str, dict[str, Any]] = {}
    limitations: list[str] = []
    for key, reason in decision.blocked.items():
        await ctx.repo.update_task(
            key, status=TaskStatus.SKIPPED.value, error={"code": "blocked", "message": reason}
        )
        await ctx.events.emit(EventType.TASK_SKIPPED, {"reason": reason}, task_key=key)
        updates[key] = {"status": TaskStatus.SKIPPED.value, "error": {"code": "blocked", "message": reason}}
        limitations.append(f"Task {key} was skipped: {reason}.")
    ready = decision.ready
    try:
        ctx.budget.check_time()
        out_of_calls = ctx.budget.research_calls_remaining() <= 0
    except BudgetExceeded:
        out_of_calls = True
    if ready and out_of_calls:
        for key in ready:
            msg = "research budget exhausted before this task could run"
            await ctx.repo.update_task(
                key, status=TaskStatus.SKIPPED.value, error={"code": "budget_exhausted", "message": msg}
            )
            await ctx.events.emit(EventType.TASK_SKIPPED, {"reason": msg}, task_key=key)
            updates[key] = {
                "status": TaskStatus.SKIPPED.value,
                "error": {"code": "budget_exhausted", "message": msg},
            }
        limitations.append(
            f"{len(ready)} task(s) were not researched because the research budget was exhausted."
        )
        ready = []
    for key in ready:
        await ctx.events.emit(EventType.TASK_SCHEDULED, {"title": tasks[key]["title"]}, task_key=key)
    return {"ready": ready, "tasks": updates, "limitations": limitations}


def route_after_schedule(state: WorkflowState) -> list[Send] | str:
    ready = state.get("ready") or []
    if ready:
        tasks = state.get("tasks", {})
        return [Send("research_task", {"task_key": k, "task_spec": tasks[k]["spec"]}) for k in ready]
    return "analyze"


async def research_task_node(state: WorkflowState, runtime: Rt) -> dict[str, Any]:
    """One research worker. Runs concurrently with other ready tasks (bounded by a semaphore)."""
    ctx = runtime.context
    key, spec = state["task_key"], state["task_spec"]
    async with ctx.worker_semaphore:
        attempt = 0
        while True:
            attempt += 1
            ctx.check_cancelled()
            started = datetime.now(UTC)
            await ctx.repo.update_task(
                key, status=TaskStatus.RUNNING.value, started_at=started, attempts=attempt
            )
            await ctx.events.emit(
                EventType.TASK_STARTED, {"title": spec["title"], "attempt": attempt}, task_key=key
            )
            try:
                outcome = await ResearchWorker(ctx, spec).run()
            except RunCancelled:
                await ctx.repo.update_task(key, status=TaskStatus.CANCELLED.value)
                raise
            except (ProviderError, NoUsableSources) as exc:
                if isinstance(exc, ProviderError) and _fatal(exc):
                    await ctx.repo.update_task(
                        key,
                        status=TaskStatus.FAILED.value,
                        error={"code": exc.kind.value, "message": exc.user_message()},
                    )
                    raise
                budget = isinstance(exc, BudgetExceeded)
                code = exc.kind.value if isinstance(exc, ProviderError) else "no_sources"
                message = exc.user_message() if isinstance(exc, ProviderError) and not budget else str(exc)
                retryable = not budget and (
                    not isinstance(exc, ProviderError)
                    or exc.kind
                    in {
                        ErrorKind.MALFORMED_OUTPUT,
                        ErrorKind.TRANSIENT,
                        ErrorKind.TIMEOUT,
                        ErrorKind.RATE_LIMITED,
                    }
                )
                if retryable and attempt < ctx.limits.max_task_attempts:
                    await ctx.repo.update_task(
                        key, status=TaskStatus.FAILED.value, error={"code": code, "message": message}
                    )
                    await ctx.repo.update_task(key, status=TaskStatus.PENDING.value)
                    await ctx.events.emit(
                        EventType.TASK_RETRY, {"attempt": attempt, "reason": message}, task_key=key
                    )
                    continue
                error = {"code": code, "message": message}
                await ctx.repo.update_task(
                    key, status=TaskStatus.FAILED.value, error=error, completed_at=datetime.now(UTC)
                )
                await ctx.events.emit(EventType.TASK_FAILED, error, task_key=key)
                await _usage(ctx)
                return {
                    "tasks": {key: {"status": TaskStatus.FAILED.value, "error": error, "attempts": attempt}},
                    "errors": [{"task": key, **error}],
                    "limitations": [f"Task {key} ({spec['title']}) failed: {message}"],
                }
            result = {
                "summary": outcome.summary,
                "findings": outcome.findings,
                "unresolved_questions": outcome.unresolved_questions,
                "decision_summary": outcome.decision_summary,
                "queries": outcome.queries,
                "sources": outcome.source_handles,
                "evidence": outcome.evidence_handles,
                "rejected_quotes": outcome.rejected_quotes,
            }
            await ctx.repo.update_task(
                key,
                status=TaskStatus.COMPLETED.value,
                result=result,
                tools_used=outcome.tools_used,
                completed_at=datetime.now(UTC),
                error=None,
            )
            await ctx.events.emit(
                EventType.TASK_COMPLETED,
                {
                    "findings": len(outcome.findings),
                    "sources": outcome.source_handles,
                    "evidence": len(outcome.evidence_handles),
                    "decision_summary": outcome.decision_summary,
                    "rejected_quotes": outcome.rejected_quotes,
                },
                task_key=key,
            )
            await _usage(ctx)
            store = ctx.store
            return {
                "tasks": {key: {"status": TaskStatus.COMPLETED.value, "attempts": attempt, **result}},
                "sources": {h: store.sources[h].public() for h in outcome.source_handles},
                "evidence": {h: vars(store.evidence[h]).copy() for h in outcome.evidence_handles},
            }


async def analyze_node(state: WorkflowState, runtime: Rt) -> dict[str, Any]:
    ctx = runtime.context
    ctx.check_cancelled()
    if not ctx.store.evidence:
        return {
            "stop_reason": "no_evidence",
            "limitations": ["No verifiable evidence was collected, so no analysis could be performed."],
        }
    await _phase(ctx, RunStatus.ANALYZING)
    try:
        result = await AnalystAgent(ctx).run(plan=state.get("plan") or {}, tasks=state.get("tasks", {}))
    except BudgetExceeded as exc:
        return await _budget_stop(ctx, exc, "analysis")
    await ctx.events.emit(
        EventType.ANALYSIS_COMPLETED,
        {
            "themes": [t["title"] for t in result.output.get("themes", [])],
            "claims": len(result.claims),
            "contradictions": len(result.output.get("contradictions", [])),
            "calculations": result.calculations,
            "dropped_references": result.dropped_references,
            "decision_summary": result.output.get("decision_summary", ""),
        },
    )
    await _usage(ctx)
    return {"analysis": result.output, "claims": result.claims, "calculations": result.calculations}


async def verify_node(state: WorkflowState, runtime: Rt) -> dict[str, Any]:
    ctx = runtime.context
    ctx.check_cancelled()
    await _phase(ctx, RunStatus.VERIFYING)
    try:
        result = await VerifierAgent(ctx).run(state.get("claims", []))
    except BudgetExceeded as exc:
        return await _budget_stop(ctx, exc, "verification")
    ids = {h: e.id for h, e in ctx.store.evidence.items()}
    await ctx.repo.replace_claims(result.claims, ids)
    statuses = evidence_statuses(result.claims)
    await ctx.repo.update_evidence_status(statuses)
    for handle, status in statuses.items():
        ctx.store.evidence[handle].verification_status = status
    await ctx.events.emit(
        EventType.VERIFICATION_COMPLETED,
        {
            "summary": result.summary,
            "recommended_research": result.recommended_research,
            "claims": [
                {"handle": c["handle"], "status": c["status"], "importance": c["importance"]}
                for c in result.claims
            ],
        },
    )
    await _usage(ctx)
    return {
        "claims": result.claims,
        "recommended_research": result.recommended_research,
        "evidence": {h: {"verification_status": s} for h, s in statuses.items()},
    }


async def synthesize_node(state: WorkflowState, runtime: Rt) -> dict[str, Any]:
    ctx = runtime.context
    ctx.check_cancelled()
    await _phase(ctx, RunStatus.SYNTHESIZING)
    plan = state.get("plan") or {}
    try:
        draft = await SynthesizerAgent(ctx).run(
            plan=plan,
            analysis=state.get("analysis") or {},
            claims=state.get("claims", []),
            calculations=state.get("calculations", []),
            revision_instructions=state.get("revision_instructions", []),
        )
    except BudgetExceeded as exc:
        return await _budget_stop(ctx, exc, "synthesis")
    report = assemble_report(
        ctx,
        draft,
        plan=plan,
        claims=state.get("claims", []),
        tasks=state.get("tasks", {}),
        calculations=state.get("calculations", []),
        revision_round=state.get("revision_round", 0),
        system_limitations=list(dict.fromkeys(state.get("limitations", []))),
    )
    report_id, version = await ctx.repo.save_report(
        kind="draft", title=report.title, markdown=report.markdown, structure=report.structure
    )
    await ctx.events.emit(
        EventType.REPORT_DRAFTED,
        {
            "report_id": report_id,
            "version": version,
            "title": report.title,
            "invalid_citations": len(report.structure["invalid_citations"]),
            "cited_sources": len(report.structure["cited_sources"]),
        },
    )
    await _usage(ctx)
    return {
        "report": {
            "id": report_id,
            "version": version,
            "title": report.title,
            "markdown": report.markdown,
            "structure": report.structure,
        }
    }


async def evaluate_node(state: WorkflowState, runtime: Rt) -> dict[str, Any]:
    ctx = runtime.context
    ctx.check_cancelled()
    await _phase(ctx, RunStatus.EVALUATING)
    report = state["report"]
    assert report is not None
    round_ = state.get("revision_round", 0)
    can_revise = (
        round_ < ctx.limits.max_revision_rounds and ctx.budget.model_calls < ctx.limits.max_model_calls - 4
    )
    try:
        verdict = await JudgeAgent(ctx).run(
            report_markdown=report["markdown"],
            structure=report["structure"],
            plan=state.get("plan") or {},
            claims=state.get("claims", []),
            tasks=state.get("tasks", {}),
            can_revise=can_revise,
        )
    except BudgetExceeded as exc:
        return {**await _budget_stop(ctx, exc, "evaluation"), "last_decision": "unevaluated"}
    data = verdict.as_dict()
    await ctx.repo.save_evaluation(
        report_id=report["id"], round_=round_, overall=verdict.overall, decision=verdict.decision, result=data
    )
    await ctx.events.emit(
        EventType.EVALUATION_COMPLETED,
        {
            "round": round_,
            "report_version": report["version"],
            "overall": verdict.overall,
            "decision": verdict.decision,
            "dimension_scores": verdict.dimension_scores,
            "hard_failures": verdict.hard_failures,
        },
    )
    await _usage(ctx)
    return {
        "evaluations": [{**data, "round": round_, "report_id": report["id"]}],
        "last_decision": verdict.decision,
    }


def route_after_evaluate(state: WorkflowState) -> str:
    return "revise" if state.get("last_decision") == "revise" and not state.get("stop_reason") else "finalize"


async def revise_node(state: WorkflowState, runtime: Rt) -> dict[str, Any]:
    ctx = runtime.context
    ctx.check_cancelled()
    await _phase(ctx, RunStatus.REVISING)
    verdict = state["evaluations"][-1]
    round_ = state.get("revision_round", 0) + 1
    tasks = state.get("tasks", {})

    research_questions = [
        r["question"] or r["instruction"] for r in verdict["revision_requests"] if r["target"] == "research"
    ]
    if verdict["unsupported_claims"] or verdict["deterministic_checks"].get("unresolved_critical_claims"):
        research_questions += [r["question"] for r in state.get("recommended_research", [])]
    research_questions = list(dict.fromkeys(q for q in research_questions if q))[
        :MAX_REVISION_TASKS_PER_ROUND
    ]

    new_specs = []
    for i, question in enumerate(research_questions, start=1):
        key = f"R{round_}{chr(64 + i)}"
        new_specs.append(
            {
                "id": key,
                "title": f"Revision research: {question[:150]}",
                "description": "Targeted follow-up requested by evaluation.",
                "questions": [question],
                "depends_on": [],
                "priority": 1,
                "required_evidence": [],
                "suggested_tools": ["web_search", "fetch_page"],
                "deliverable": "Evidence addressing the gap",
                "completion_criteria": [],
                "estimated_searches": 1,
            }
        )
    if new_specs:
        from app.agents.schemas import PlannedTask, ResearchPlan

        validate_plan(
            ResearchPlan(
                objective=ctx.objective,
                research_questions=research_questions,
                tasks=[PlannedTask.model_validate(s) for s in new_specs],
            ),
            max_tasks=MAX_REVISION_TASKS_PER_ROUND,
            existing_keys=frozenset(tasks),
        )
        await ctx.repo.create_tasks(new_specs, origin="revision", revision_round=round_)

    # Targeted retry: failed tasks with transient causes get one more chance.
    retry_updates: dict[str, dict[str, Any]] = {}
    for key, t in tasks.items():
        if t["status"] == TaskStatus.FAILED.value and (t.get("error") or {}).get("code") in {
            "no_sources",
            "timeout",
            "transient",
            "malformed_output",
        }:
            await ctx.repo.update_task(key, status=TaskStatus.PENDING.value)
            retry_updates[key] = {"status": TaskStatus.PENDING.value}

    instructions = [r["instruction"] for r in verdict["revision_requests"] if r["target"] == "synthesis"]
    instructions += [f"Fix: {h}" for h in verdict["hard_failures"]]
    instructions += [f"Address: {d}" for d in verdict["deficiencies"][:5]]
    await ctx.repo.update_run(revision_round=round_)
    entry = {
        "round": round_,
        "new_tasks": [s["id"] for s in new_specs],
        "retried_tasks": list(retry_updates),
        "synthesis_instructions": instructions,
        "triggered_by_score": verdict["overall"],
        "hard_failures": verdict["hard_failures"],
    }
    await ctx.events.emit(EventType.REVISION_REQUESTED, entry)
    return {
        "revision_round": round_,
        "revision_instructions": instructions,
        "revision_history": [entry],
        "tasks": {
            **{s["id"]: _task_view(s, origin="revision", revision_round=round_) for s in new_specs},
            **retry_updates,
        },
    }


def route_after_revise(state: WorkflowState) -> str:
    pending = any(t["status"] == TaskStatus.PENDING.value for t in state.get("tasks", {}).values())
    return "schedule" if pending else "synthesize"


def route_after_analysis_phase(next_node: str) -> Any:
    def route(state: WorkflowState) -> str:
        return "finalize" if state.get("stop_reason") else next_node

    return route


async def finalize_node(state: WorkflowState, runtime: Rt) -> dict[str, Any]:
    ctx = runtime.context
    report = state.get("report")
    limitations = list(dict.fromkeys(state.get("limitations", [])))
    evaluations = state.get("evaluations", [])
    last = evaluations[-1] if evaluations else None
    final_score = last["overall"] if last else None

    if report is not None and state.get("last_decision") == "pass":
        outcome, kind = RunStatus.COMPLETED, "final"
    elif report is not None:
        outcome, kind = RunStatus.COMPLETED_WITH_LIMITATIONS, "best_effort"
        if last is None:
            limitations.append("The final report was not evaluated because the run stopped early.")
        else:
            limitations.append(
                f"The report did not meet the quality bar after {state.get('revision_round', 0)} revision round(s) "
                f"(score {last['overall']}); unresolved: "
                + ("; ".join(last["hard_failures"]) or "score below threshold")
                + "."
            )
    elif ctx.store.evidence:
        partial = build_partial_report(ctx, state.get("tasks", {}), limitations)
        report_id, version = await ctx.repo.save_report(
            kind="partial", title=partial.title, markdown=partial.markdown, structure=partial.structure
        )
        report = {"id": report_id, "version": version, "title": partial.title}
        outcome, kind = RunStatus.COMPLETED_WITH_LIMITATIONS, "partial"
    else:
        raise WorkflowFailure(
            "no_evidence",
            "No verifiable evidence could be collected. "
            + (" ".join(limitations[:3]) if limitations else ""),
        )

    if kind != "partial":
        await ctx.repo.set_report_kind(report["id"], kind)
    snapshot = ctx.budget.snapshot()
    await ctx.repo.set_status(
        outcome.value,
        final_report_id=report["id"],
        final_score=final_score,
        limitations=limitations,
        usage=snapshot,
        completed_at=datetime.now(UTC),
        lease_owner=None,
        lease_expires_at=None,
    )
    await ctx.events.emit(
        EventType.RUN_COMPLETED,
        {
            "status": outcome.value,
            "report_id": report["id"],
            "report_kind": kind,
            "score": final_score,
            "limitations": limitations,
            "usage": snapshot,
        },
    )
    return {"outcome": outcome.value}


# ---------------------------------------------------------------------------------- graph
def start_route(state: WorkflowState) -> str:
    return "schedule" if state.get("plan") else "plan"


def build_graph() -> CompiledStateGraph[WorkflowState, RunContext, WorkflowState, WorkflowState]:
    g: StateGraph[WorkflowState, RunContext, WorkflowState, WorkflowState] = StateGraph(
        WorkflowState, context_schema=RunContext
    )
    g.add_node("plan", plan_node)
    g.add_node("schedule", schedule_node)
    g.add_node("research_task", research_task_node)
    g.add_node("analyze", analyze_node)
    g.add_node("verify", verify_node)
    g.add_node("synthesize", synthesize_node)
    g.add_node("evaluate", evaluate_node)
    g.add_node("revise", revise_node)
    g.add_node("finalize", finalize_node)

    g.add_conditional_edges(START, start_route, ["plan", "schedule"])
    g.add_edge("plan", "schedule")
    g.add_conditional_edges("schedule", route_after_schedule, ["research_task", "analyze"])
    g.add_edge("research_task", "schedule")
    g.add_conditional_edges("analyze", route_after_analysis_phase("verify"), ["verify", "finalize"])
    g.add_conditional_edges("verify", route_after_analysis_phase("synthesize"), ["synthesize", "finalize"])
    g.add_conditional_edges("synthesize", route_after_analysis_phase("evaluate"), ["evaluate", "finalize"])
    g.add_conditional_edges("evaluate", route_after_evaluate, ["revise", "finalize"])
    g.add_conditional_edges("revise", route_after_revise, ["schedule", "synthesize"])
    g.add_edge("finalize", END)
    return g.compile()


GRAPH_NODES = [
    "plan",
    "schedule",
    "research_task",
    "analyze",
    "verify",
    "synthesize",
    "evaluate",
    "revise",
    "finalize",
]
