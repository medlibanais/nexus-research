"""Research plan validation and dependency-aware scheduling over a task DAG."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.agents.schemas import PLAN_TOOLS, ResearchPlan
from app.orchestration.lifecycle import TaskStatus


class PlanValidationError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def find_cycle(edges: Mapping[str, list[str]]) -> list[str] | None:
    """Return one dependency cycle (as a list of ids) or None. ``edges[a]`` = tasks a depends on."""
    white, grey, black = 0, 1, 2
    color = dict.fromkeys(edges, white)
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        color[node] = grey
        stack.append(node)
        for dep in edges.get(node, []):
            if dep not in color:
                continue
            if color[dep] == grey:
                return [*stack[stack.index(dep) :], dep]
            if color[dep] == white:
                found = visit(dep)
                if found:
                    return found
        stack.pop()
        color[node] = black
        return None

    for node in sorted(edges):
        if color[node] == white:
            cycle = visit(node)
            if cycle:
                return cycle
    return None


def validate_plan(plan: ResearchPlan, *, max_tasks: int, existing_keys: frozenset[str] = frozenset()) -> None:
    """Reject duplicate ids, unknown or self dependencies, cycles, invalid tools and oversize plans."""
    problems: list[str] = []
    ids = [t.id for t in plan.tasks]
    if len(plan.tasks) > max_tasks:
        problems.append(f"plan has {len(plan.tasks)} tasks; the limit for this run is {max_tasks}")
    dupes = sorted({i for i in ids if ids.count(i) > 1} | (set(ids) & existing_keys))
    if dupes:
        problems.append(f"duplicate task ids: {', '.join(dupes)}")
    known = set(ids) | set(existing_keys)
    for task in plan.tasks:
        if task.id in task.depends_on:
            problems.append(f"task {task.id} depends on itself")
        unknown = [d for d in task.depends_on if d not in known]
        if unknown:
            problems.append(f"task {task.id} depends on unknown tasks: {', '.join(unknown)}")
        bad_tools = [t for t in task.suggested_tools if t not in PLAN_TOOLS]
        if bad_tools:
            problems.append(f"task {task.id} requests unavailable tools: {', '.join(bad_tools)}")
    cycle = find_cycle({t.id: list(t.depends_on) for t in plan.tasks})
    if cycle:
        problems.append("cyclic dependency: " + " -> ".join(cycle))
    if problems:
        raise PlanValidationError(problems)


def topological_levels(deps: Mapping[str, list[str]]) -> list[list[str]]:
    """Group tasks into levels where each level only depends on earlier levels (for display)."""
    remaining = {k: set(v) & set(deps) for k, v in deps.items()}
    levels: list[list[str]] = []
    done: set[str] = set()
    while remaining:
        level = sorted(k for k, v in remaining.items() if v <= done)
        if not level:
            raise PlanValidationError(["cycle detected while levelling tasks"])
        levels.append(level)
        done.update(level)
        for k in level:
            remaining.pop(k)
    return levels


@dataclass(frozen=True)
class ScheduleDecision:
    ready: list[str]
    blocked: dict[str, str]  # task -> reason it can never run
    finished: bool


def schedule(
    statuses: Mapping[str, str], deps: Mapping[str, list[str]], priorities: Mapping[str, int]
) -> ScheduleDecision:
    """Pick runnable tasks: pending tasks whose dependencies all completed.

    A pending task whose dependency failed/skipped/cancelled is blocked (it would lack the input it
    was planned around); the orchestrator marks it skipped and continues with the rest.
    """
    ready: list[str] = []
    blocked: dict[str, str] = {}
    for key, status in statuses.items():
        if status != TaskStatus.PENDING:
            continue
        dep_states = [statuses.get(d, TaskStatus.COMPLETED) for d in deps.get(key, [])]
        failed = [
            d
            for d, s in zip(deps.get(key, []), dep_states, strict=True)
            if s in {TaskStatus.FAILED, TaskStatus.SKIPPED, TaskStatus.CANCELLED}
        ]
        if failed:
            blocked[key] = f"dependency did not complete: {', '.join(failed)}"
        elif all(s == TaskStatus.COMPLETED for s in dep_states):
            ready.append(key)
    ready.sort(key=lambda k: (priorities.get(k, 2), k))
    still_pending = any(
        s in {TaskStatus.PENDING, TaskStatus.RUNNING} for k, s in statuses.items() if k not in blocked
    )
    return ScheduleDecision(ready=ready, blocked=blocked, finished=not ready and not still_pending)
