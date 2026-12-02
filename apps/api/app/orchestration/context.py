"""Runtime context injected into every graph node (never part of the checkpointed state).

Holds collaborators that must not be serialized into workflow state: model clients (which hold
resolved credentials inside their provider adapters), tools, the evidence store, budget, the
repository and the event emitter.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from app.evidence.store import EvidenceStore
from app.orchestration.budget import RunBudget, RunLimits
from app.orchestration.events import EventEmitter, EventType
from app.providers.client import LLMClient
from app.repositories.research import RunRepository
from app.tools.base import Tool, ToolBox, ToolInvocation

AGENT_ROLES = ("planner", "researcher", "analyst", "verifier", "synthesizer", "judge")


class RunCancelled(Exception):
    pass


@dataclass
class RunContext:
    run_id: str
    mode: str
    objective: str
    instructions: str
    preferences: dict[str, Any]
    limits: RunLimits
    llm: dict[str, LLMClient]
    tools: dict[str, Tool]
    store: EvidenceStore
    budget: RunBudget
    repo: RunRepository
    events: EventEmitter
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    worker_semaphore: asyncio.Semaphore = field(init=False)
    searched_queries: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.worker_semaphore = asyncio.Semaphore(self.limits.max_concurrent_workers)

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise RunCancelled()

    def toolbox(self, role: str, task_key: str | None = None) -> ToolBox:
        async def observe(inv: ToolInvocation) -> None:
            await self.events.emit(
                EventType.TOOL_INVOKED,
                {
                    "tool": inv.tool,
                    "role": inv.role,
                    "ok": inv.ok,
                    "duration_ms": inv.duration_ms,
                    "summary": inv.summary[:200],
                    "error": inv.error,
                },
                task_key=task_key,
            )

        return ToolBox(role=role, tools=self.tools, observer=observe, gate=self.budget.gate_tool)
