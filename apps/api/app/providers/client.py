"""High-level model client used by agents.

Agents never touch provider SDKs or HTTP: they call :meth:`LLMClient.structured` with a Pydantic
schema. This class owns structured-output strategy selection (native schema, forced tool, JSON
mode, or prompt-only), JSON extraction, validation with one repair attempt, retries, optional
user-configured fallbacks, budget enforcement, global concurrency limits and usage recording.
"""

from __future__ import annotations

import asyncio
import functools
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from app.providers.base import (
    ChatMessage,
    ErrorKind,
    GenerationRequest,
    GenerationResult,
    LLMProvider,
    ProviderError,
)
from app.providers.retry import RetryPolicy, Sleep, with_retries


@dataclass(frozen=True)
class ModelTarget:
    provider: LLMProvider
    model: str
    temperature: float | None = None
    pricing: dict[str, float] | None = None  # {"input_per_mtok": .., "output_per_mtok": ..}


@dataclass
class CallRecord:
    role: str
    purpose: str
    provider_kind: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int
    cost_estimate_usd: float | None
    success: bool
    fallback_used: bool
    error_kind: str | None = None


class BudgetGuard:
    """Interface implemented by :class:`app.orchestration.budget.RunBudget`."""

    def reserve_model_call(self, role: str) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def record_usage(self, record: CallRecord) -> None:  # pragma: no cover - interface
        raise NotImplementedError


UsageSink = Callable[[CallRecord], Awaitable[None] | None]

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json(text: str) -> dict[str, Any]:
    """Extract the first JSON object from model text (handles code fences and prose)."""
    candidates = [m.group(1).strip() for m in _FENCE.finditer(text)] + [text.strip()]
    for candidate in candidates:
        start = candidate.find("{")
        if start < 0:
            continue
        decoder = json.JSONDecoder()
        try:
            obj, _ = decoder.raw_decode(candidate[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    raise ValueError("no JSON object found in model output")


def estimate_cost(
    pricing: dict[str, float] | None, input_tokens: int | None, output_tokens: int | None
) -> float | None:
    if not pricing or input_tokens is None or output_tokens is None:
        return None
    try:
        return round(
            input_tokens / 1e6 * float(pricing["input_per_mtok"])
            + output_tokens / 1e6 * float(pricing["output_per_mtok"]),
            6,
        )
    except (KeyError, TypeError, ValueError):
        return None


def _schema_instructions(schema: dict[str, Any]) -> str:
    return (
        "\n\nRespond with a single JSON object that validates against this JSON Schema. "
        "Do not include any text outside the JSON.\n<json_schema>\n"
        + json.dumps(schema, separators=(",", ":"))
        + "\n</json_schema>"
    )


class LLMClient:
    def __init__(
        self,
        *,
        role: str,
        primary: ModelTarget,
        fallbacks: list[ModelTarget] | None = None,
        retry: RetryPolicy | None = None,
        budget: BudgetGuard | None = None,
        usage_sink: UsageSink | None = None,
        semaphore: asyncio.Semaphore | None = None,
        sleep: Sleep = asyncio.sleep,
        default_timeout: float = 120.0,
    ) -> None:
        self.role = role
        self.primary = primary
        self.fallbacks = fallbacks or []
        self._retry = retry or RetryPolicy()
        self._budget = budget
        self._usage_sink = usage_sink
        self._semaphore = semaphore
        self._sleep = sleep
        self._timeout = default_timeout

    @property
    def model_label(self) -> str:
        return f"{self.primary.provider.kind}:{self.primary.model}"

    async def _record(self, record: CallRecord) -> None:
        if self._budget is not None:
            self._budget.record_usage(record)
        if self._usage_sink is not None:
            maybe = self._usage_sink(record)
            if asyncio.iscoroutine(maybe):
                await maybe

    async def _call_once(
        self, target: ModelTarget, request: GenerationRequest, fallback: bool
    ) -> GenerationResult:
        if self._budget is not None:
            self._budget.reserve_model_call(self.role)
        try:
            if self._semaphore is not None:
                async with self._semaphore:
                    result = await target.provider.generate(request)
            else:
                result = await target.provider.generate(request)
        except ProviderError as err:
            await self._record(
                CallRecord(
                    self.role,
                    request.purpose,
                    target.provider.kind,
                    target.model,
                    None,
                    None,
                    0,
                    None,
                    success=False,
                    fallback_used=fallback,
                    error_kind=err.kind.value,
                )
            )
            raise
        await self._record(
            CallRecord(
                self.role,
                request.purpose,
                target.provider.kind,
                result.model,
                result.usage.input_tokens,
                result.usage.output_tokens,
                result.latency_ms,
                estimate_cost(target.pricing, result.usage.input_tokens, result.usage.output_tokens),
                success=True,
                fallback_used=fallback,
            )
        )
        return result

    async def _generate_with_policy(
        self, build: Callable[[ModelTarget], GenerationRequest]
    ) -> tuple[GenerationResult, ModelTarget]:
        targets = [self.primary, *self.fallbacks]
        last_error: ProviderError | None = None
        for index, target in enumerate(targets):
            request = build(target)
            try:
                result = await with_retries(
                    functools.partial(self._call_once, target, request, fallback=index > 0),
                    self._retry,
                    sleep=self._sleep,
                )
                return result, target
            except ProviderError as err:
                last_error = err
                # Only fall back for availability problems; auth/config errors need user action.
                if err.kind not in {
                    ErrorKind.TRANSIENT,
                    ErrorKind.RATE_LIMITED,
                    ErrorKind.TIMEOUT,
                    ErrorKind.MALFORMED_OUTPUT,
                    ErrorKind.CONTEXT_LENGTH,
                }:
                    raise
        assert last_error is not None
        raise last_error

    async def text(self, *, system: str, user: str, purpose: str, max_output_tokens: int = 1024) -> str:
        def build(t: ModelTarget) -> GenerationRequest:
            return GenerationRequest(
                model=t.model,
                messages=[ChatMessage("user", user)],
                system=system,
                temperature=t.temperature,
                max_output_tokens=max_output_tokens,
                timeout_seconds=self._timeout,
                purpose=purpose,
            )

        result, _ = await self._generate_with_policy(build)
        return result.text

    async def structured[T: BaseModel](
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        purpose: str,
        max_output_tokens: int = 4096,
    ) -> T:
        json_schema = schema.model_json_schema()
        schema_name = re.sub(r"[^a-zA-Z0-9_]", "_", schema.__name__)[:64]

        def build(t: ModelTarget, messages: list[ChatMessage] | None = None) -> GenerationRequest:
            mode = t.provider.capabilities(t.model).structured_output
            prompt_schema = mode in {"json_object", "prompt"}
            return GenerationRequest(
                model=t.model,
                messages=messages
                or [ChatMessage("user", user + (_schema_instructions(json_schema) if prompt_schema else ""))],
                system=system,
                temperature=t.temperature,
                max_output_tokens=max_output_tokens,
                timeout_seconds=self._timeout,
                response_schema=json_schema if mode != "prompt" else None,
                schema_name=schema_name,
                purpose=purpose,
            )

        result, target = await self._generate_with_policy(build)
        try:
            return self._parse(result, schema)
        except (ValueError, ValidationError) as first_error:
            # One repair round-trip with the validation errors (no chain-of-thought requested).
            first = build(target)
            repair_messages = [
                *first.messages,
                ChatMessage("assistant", result.text or json.dumps(result.structured or {})),
                ChatMessage(
                    "user",
                    "Your previous output did not match the required JSON structure. Errors: "
                    + _short_errors(first_error)
                    + ". Return only the corrected JSON object.",
                ),
            ]
            repaired, _ = await self._generate_with_policy(lambda t: build(t, repair_messages))
            try:
                return self._parse(repaired, schema)
            except (ValueError, ValidationError) as exc:
                raise ProviderError(
                    ErrorKind.MALFORMED_OUTPUT,
                    f"{self.role} output failed validation after repair: {_short_errors(exc)}",
                    provider=target.provider.kind,
                ) from exc

    @staticmethod
    def _parse[T: BaseModel](result: GenerationResult, schema: type[T]) -> T:
        data = result.structured if result.structured is not None else extract_json(result.text)
        return schema.model_validate(data)


def _short_errors(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        parts = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5]]
        return "; ".join(parts)
    return str(exc)[:200]
