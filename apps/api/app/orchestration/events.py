"""Typed execution events. Persisted with a per-run sequence number used as the SSE event id."""

from __future__ import annotations

import asyncio
import enum
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from app.core.logging import redact


class EventType(enum.StrEnum):
    RUN_CREATED = "run.created"
    RUN_STARTED = "run.started"
    RUN_RESUMED = "run.resumed"
    PHASE_CHANGED = "run.phase_changed"
    PLAN_GENERATED = "plan.generated"
    PLAN_REJECTED = "plan.rejected"
    TASK_SCHEDULED = "task.scheduled"
    TASK_STARTED = "task.started"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"
    TASK_SKIPPED = "task.skipped"
    TASK_RETRY = "task.retry"
    TOOL_INVOKED = "tool.invoked"
    SOURCE_RETRIEVED = "source.retrieved"
    EVIDENCE_EXTRACTED = "evidence.extracted"
    ANALYSIS_COMPLETED = "analysis.completed"
    VERIFICATION_COMPLETED = "verification.completed"
    REPORT_DRAFTED = "report.drafted"
    EVALUATION_COMPLETED = "evaluation.completed"
    REVISION_REQUESTED = "revision.requested"
    BUDGET_EXHAUSTED = "budget.exhausted"
    USAGE_UPDATED = "usage.updated"
    MODEL_FALLBACK = "model.fallback"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"
    RUN_CANCELLED = "run.cancelled"


TERMINAL_EVENTS = frozenset({EventType.RUN_COMPLETED, EventType.RUN_FAILED, EventType.RUN_CANCELLED})

EventWriter = Callable[[int, str, str | None, dict[str, Any], datetime], Awaitable[None]]


class EventEmitter:
    """Allocates monotonically increasing per-run sequence numbers and persists events.

    One emitter exists per run per worker; the lock serialises concurrent emits from parallel
    research tasks. If another worker has taken over the run, the unique (run_id, seq) constraint
    makes this worker's writes fail, which aborts the stale execution.
    """

    def __init__(self, writer: EventWriter, start_seq: int = 0) -> None:
        self._writer = writer
        self._seq = start_seq
        self._lock = asyncio.Lock()

    @property
    def last_seq(self) -> int:
        return self._seq

    async def emit(
        self, type_: EventType, payload: dict[str, Any] | None = None, *, task_key: str | None = None
    ) -> int:
        safe_payload = redact(payload or {})
        async with self._lock:
            self._seq += 1
            seq = self._seq
            await self._writer(seq, type_.value, task_key, safe_payload, datetime.now(UTC))
        return seq
