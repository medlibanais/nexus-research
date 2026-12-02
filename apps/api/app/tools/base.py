"""Research tool interface with programmatic least-privilege enforcement.

Agents receive a :class:`ToolBox` scoped to their role. A tool not in the role's allow-list cannot
be invoked regardless of what a prompt (or injected content) asks for. There is deliberately no
shell, filesystem, environment or credential tool.
"""

from __future__ import annotations

import asyncio
import enum
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel


class ToolPermission(enum.StrEnum):
    NETWORK_SEARCH = "network:search"
    NETWORK_FETCH = "network:fetch_public"
    COMPUTE = "compute:deterministic"


class ToolError(Exception):
    def __init__(self, tool: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(f"{tool}: {message}")
        self.tool = tool
        self.message = message
        self.retryable = retryable


class ToolPermissionDenied(ToolError):
    pass


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    permissions: frozenset[ToolPermission]
    timeout_seconds: float
    error_behavior: str
    resource_limits: str


class Tool(Protocol):
    spec: ToolSpec

    async def run(self, args: BaseModel) -> BaseModel: ...


# Which tools each agent role may use. Enforced in ToolBox.invoke, not in prompts.
ROLE_TOOLS: dict[str, frozenset[str]] = {
    "researcher": frozenset({"web_search", "fetch_page", "calculator"}),
    "analyst": frozenset({"calculator"}),
    "verifier": frozenset(),
    "synthesizer": frozenset(),
    "judge": frozenset(),
    "planner": frozenset(),
    "baseline": frozenset({"web_search", "fetch_page"}),
}


@dataclass
class ToolInvocation:
    tool: str
    role: str
    ok: bool
    duration_ms: int
    summary: str
    error: str | None = None


ToolObserver = Callable[[ToolInvocation], Awaitable[None]]
ToolGate = Callable[[str], None]  # raises when a budget forbids invoking this tool


@dataclass
class ToolBox:
    role: str
    tools: dict[str, Tool]
    observer: ToolObserver | None = None
    gate: ToolGate | None = None
    invocations: list[ToolInvocation] = field(default_factory=list)

    def allowed(self) -> frozenset[str]:
        return ROLE_TOOLS.get(self.role, frozenset()) & frozenset(self.tools)

    async def invoke(self, name: str, args: BaseModel | dict[str, Any], *, summary: str = "") -> BaseModel:
        if name not in self.allowed():
            raise ToolPermissionDenied(name, f"role {self.role!r} is not permitted to use this tool")
        tool = self.tools[name]
        parsed = args if isinstance(args, BaseModel) else tool.spec.input_model.model_validate(args)
        if self.gate is not None:
            self.gate(name)
        started = time.perf_counter()
        try:
            result = await asyncio.wait_for(tool.run(parsed), timeout=tool.spec.timeout_seconds)
        except TimeoutError as exc:
            await self._observe(ToolInvocation(name, self.role, False, _ms(started), summary, "timeout"))
            raise ToolError(name, "timed out", retryable=True) from exc
        except ToolError as exc:
            await self._observe(ToolInvocation(name, self.role, False, _ms(started), summary, exc.message))
            raise
        await self._observe(ToolInvocation(name, self.role, True, _ms(started), summary))
        return result

    async def _observe(self, inv: ToolInvocation) -> None:
        self.invocations.append(inv)
        if self.observer is not None:
            await self.observer(inv)


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
