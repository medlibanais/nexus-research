"""Explicit lifecycle state machines for research runs and tasks."""

from __future__ import annotations

import enum


class RunStatus(enum.StrEnum):
    QUEUED = "queued"
    PLANNING = "planning"
    RESEARCHING = "researching"
    ANALYZING = "analyzing"
    VERIFYING = "verifying"
    SYNTHESIZING = "synthesizing"
    EVALUATING = "evaluating"
    REVISING = "revising"
    COMPLETED = "completed"
    COMPLETED_WITH_LIMITATIONS = "completed_with_limitations"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_RUN_STATUSES = frozenset(
    {RunStatus.COMPLETED, RunStatus.COMPLETED_WITH_LIMITATIONS, RunStatus.FAILED, RunStatus.CANCELLED}
)
ACTIVE_RUN_STATUSES = frozenset(set(RunStatus) - TERMINAL_RUN_STATUSES - {RunStatus.QUEUED})

_WORK = {
    RunStatus.PLANNING,
    RunStatus.RESEARCHING,
    RunStatus.ANALYZING,
    RunStatus.VERIFYING,
    RunStatus.SYNTHESIZING,
    RunStatus.EVALUATING,
    RunStatus.REVISING,
}
_ENDINGS = set(TERMINAL_RUN_STATUSES)

RUN_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    # A recovered job may resume directly into any work phase.
    RunStatus.QUEUED: frozenset(_WORK | {RunStatus.FAILED, RunStatus.CANCELLED}),
    RunStatus.PLANNING: frozenset({RunStatus.RESEARCHING, RunStatus.QUEUED, *_ENDINGS}),
    RunStatus.RESEARCHING: frozenset({RunStatus.ANALYZING, RunStatus.QUEUED, *_ENDINGS}),
    RunStatus.ANALYZING: frozenset({RunStatus.VERIFYING, RunStatus.QUEUED, *_ENDINGS}),
    RunStatus.VERIFYING: frozenset({RunStatus.SYNTHESIZING, RunStatus.QUEUED, *_ENDINGS}),
    RunStatus.SYNTHESIZING: frozenset({RunStatus.EVALUATING, RunStatus.QUEUED, *_ENDINGS}),
    RunStatus.EVALUATING: frozenset({RunStatus.REVISING, RunStatus.QUEUED, *_ENDINGS}),
    RunStatus.REVISING: frozenset(
        {RunStatus.RESEARCHING, RunStatus.SYNTHESIZING, RunStatus.QUEUED, *_ENDINGS}
    ),
    RunStatus.COMPLETED: frozenset(),
    RunStatus.COMPLETED_WITH_LIMITATIONS: frozenset(),
    RunStatus.FAILED: frozenset(),
    RunStatus.CANCELLED: frozenset(),
}


class TaskStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"  # dependency failed, budget exhausted or run cancelled
    CANCELLED = "cancelled"


TASK_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.PENDING: frozenset({TaskStatus.RUNNING, TaskStatus.SKIPPED, TaskStatus.CANCELLED}),
    # RUNNING -> PENDING happens when a crashed worker's task is recovered.
    TaskStatus.RUNNING: frozenset(
        {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.PENDING, TaskStatus.CANCELLED}
    ),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.FAILED: frozenset({TaskStatus.PENDING}),  # targeted retry
    TaskStatus.SKIPPED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
}

FINISHED_TASK_STATUSES = frozenset(
    {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.SKIPPED, TaskStatus.CANCELLED}
)


class InvalidTransition(Exception):
    pass


def check_run_transition(current: str, new: str) -> None:
    cur, nxt = RunStatus(current), RunStatus(new)
    if cur == nxt and cur not in TERMINAL_RUN_STATUSES:
        return
    if nxt not in RUN_TRANSITIONS[cur]:
        raise InvalidTransition(f"run cannot move from {cur} to {nxt}")


def check_task_transition(current: str, new: str) -> None:
    cur, nxt = TaskStatus(current), TaskStatus(new)
    if nxt not in TASK_TRANSITIONS[cur]:
        raise InvalidTransition(f"task cannot move from {cur} to {nxt}")
