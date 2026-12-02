"""Deterministic mock provider for tests and the clearly-labelled demonstration mode.

The mock does not call any model. Each request carries a ``purpose`` tag; a registered handler
for that purpose derives a deterministic structured response from the request's data block (the
same JSON evidence an LLM would receive). Results are therefore reproducible and grounded only in
fixture content. Token counts are synthetic (characters / 4) and every run using this provider is
labelled ``demo``.

Failure injection (``faults``) lets tests simulate timeouts, rate limits, malformed output and
authentication errors for chosen purposes.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.providers.base import (
    ErrorKind,
    GenerationRequest,
    GenerationResult,
    LLMProvider,
    ModelInfo,
    ProviderCapabilities,
    ProviderError,
    TokenUsage,
)

MockHandler = Callable[[GenerationRequest, dict[str, Any]], dict[str, Any] | str]

MOCK_MODELS = ["mock-deterministic-1"]


@dataclass
class FaultSpec:
    """Inject ``kind`` for requests whose purpose starts with ``purpose`` (first ``times`` calls)."""

    purpose: str
    kind: str  # an ErrorKind value or "malformed" / "delay"
    times: int = 1
    delay_seconds: float = 0.0
    hits: int = field(default=0)


def extract_data_block(text: str) -> dict[str, Any]:
    start, end = text.rfind("<research_data>"), text.rfind("</research_data>")
    if start < 0 or end < 0:
        return {}
    try:
        data = json.loads(text[start + len("<research_data>") : end])
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


class MockProvider(LLMProvider):
    kind = "mock"

    def __init__(
        self,
        handlers: dict[str, MockHandler],
        *,
        faults: list[FaultSpec] | None = None,
        latency_seconds: float = 0.0,
    ) -> None:
        self._handlers = handlers
        self._faults = faults or []
        self._latency = latency_seconds
        self.calls: list[str] = []

    def capabilities(self, model: str | None = None) -> ProviderCapabilities:
        return ProviderCapabilities(
            structured_output="json_schema",
            tool_calling=False,
            streaming=False,
            usage_reporting=True,
            model_discovery=True,
            context_window=128_000,
            notes=["Deterministic simulation: no model is called; token counts are synthetic."],
        )

    async def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(id=m, display_name="Mock (deterministic)") for m in MOCK_MODELS]

    def _apply_faults(self, purpose: str) -> str | None:
        for fault in self._faults:
            if purpose.startswith(fault.purpose) and fault.hits < fault.times:
                fault.hits += 1
                return fault.kind
        return None

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        self.calls.append(request.purpose)
        if self._latency:
            await asyncio.sleep(self._latency)
        fault = self._apply_faults(request.purpose)
        if fault == "delay":
            await asyncio.sleep(next(f.delay_seconds for f in self._faults if f.kind == "delay"))
        elif fault is not None and fault != "malformed":
            raise ProviderError(
                ErrorKind(fault),
                f"injected {fault} fault",
                provider=self.kind,
                retry_after=0.0 if fault == "rate_limited" else None,
            )

        if request.purpose == "connection_test":
            payload: dict[str, Any] | str = "ok"
        else:
            handler = self._handlers.get(request.purpose.split(":")[0])
            if handler is None:
                raise ProviderError(
                    ErrorKind.UNSUPPORTED,
                    f"mock has no behaviour for {request.purpose!r}",
                    provider=self.kind,
                )
            last_user = next((m.content for m in reversed(request.messages) if m.role == "user"), "")
            data = extract_data_block(
                request.messages[0].content if request.messages else ""
            ) or extract_data_block(last_user)
            payload = handler(request, data)

        if fault == "malformed":
            text = '{"this is": not valid json'
        else:
            text = payload if isinstance(payload, str) else json.dumps(payload)
        prompt_chars = len(request.system) + sum(len(m.content) for m in request.messages)
        return GenerationResult(
            text=text,
            model=request.model,
            usage=TokenUsage(input_tokens=max(1, prompt_chars // 4), output_tokens=max(1, len(text) // 4)),
            latency_ms=int(self._latency * 1000),
            finish_reason="stop",
        )
