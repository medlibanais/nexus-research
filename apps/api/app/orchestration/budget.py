"""Per-run resource limits and their enforcement.

Every run has hard limits (model calls, tokens, searches, sources, duration, revisions, optional
estimated spend). Checks happen *before* a model call or tool invocation, so a run can never
exceed its model-call or search limits. A share of the model-call budget is reserved for the
post-research phases so that research cannot starve analysis, verification and synthesis.
"""

from __future__ import annotations

import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.providers.base import ErrorKind, ProviderError
from app.providers.client import BudgetGuard, CallRecord

Depth = Literal["quick", "standard", "deep"]


class RunLimits(BaseModel):
    max_tasks: int = Field(ge=1, le=20)
    max_concurrent_workers: int = Field(ge=1, le=16)
    max_model_calls: int = Field(ge=5, le=500)
    max_search_requests: int = Field(ge=0, le=200)
    max_sources: int = Field(ge=1, le=200)
    max_sources_per_task: int = Field(ge=1, le=20)
    max_queries_per_task: int = Field(ge=1, le=4)
    max_content_chars_per_source: int = Field(ge=1000, le=60_000)
    max_duration_seconds: int = Field(ge=30, le=4 * 3600)
    max_total_tokens: int | None = Field(default=None, ge=10_000)
    max_revision_rounds: int = Field(ge=0, le=3)
    max_estimated_cost_usd: float | None = Field(default=None, ge=0)
    max_task_attempts: int = Field(default=2, ge=1, le=3)
    # Fraction of model calls the research phase may consume.
    research_call_share: float = Field(default=0.6, ge=0.2, le=0.9)


DEPTH_PRESETS: dict[str, RunLimits] = {
    "quick": RunLimits(
        max_tasks=3,
        max_concurrent_workers=3,
        max_model_calls=24,
        max_search_requests=6,
        max_sources=12,
        max_sources_per_task=3,
        max_queries_per_task=1,
        max_content_chars_per_source=6000,
        max_duration_seconds=300,
        max_revision_rounds=1,
    ),
    "standard": RunLimits(
        max_tasks=5,
        max_concurrent_workers=4,
        max_model_calls=60,
        max_search_requests=15,
        max_sources=30,
        max_sources_per_task=4,
        max_queries_per_task=2,
        max_content_chars_per_source=10_000,
        max_duration_seconds=900,
        max_revision_rounds=2,
    ),
    "deep": RunLimits(
        max_tasks=8,
        max_concurrent_workers=6,
        max_model_calls=140,
        max_search_requests=40,
        max_sources=60,
        max_sources_per_task=6,
        max_queries_per_task=3,
        max_content_chars_per_source=16_000,
        max_duration_seconds=1800,
        max_revision_rounds=2,
    ),
}


class BudgetExceeded(ProviderError):
    def __init__(self, limit: str, detail: str) -> None:
        super().__init__(ErrorKind.BUDGET_EXHAUSTED, f"{limit} limit reached: {detail}")
        self.limit = limit


class RunBudget(BudgetGuard):
    def __init__(self, limits: RunLimits, *, prior_usage: dict[str, Any] | None = None) -> None:
        self.limits = limits
        self._clock = time.monotonic
        prior: dict[str, Any] = {k: v for k, v in (prior_usage or {}).items() if v is not None}
        # A resumed run keeps the time already spent by earlier attempts.
        self.started_at = self._clock() - float(prior.get("elapsed_seconds", 0.0))
        self.model_calls = int(prior.get("model_calls", 0))
        self.research_model_calls = int(prior.get("research_model_calls", 0))
        self.search_requests = int(prior.get("search_requests", 0))
        self.fetches = int(prior.get("fetches", 0))
        self.input_tokens = int(prior.get("input_tokens", 0))
        self.output_tokens = int(prior.get("output_tokens", 0))
        self.tokens_unknown_calls = int(prior.get("tokens_unknown_calls", 0))
        self.cost_usd = float(prior.get("cost_usd", 0.0))
        self.cost_unknown_calls = int(prior.get("cost_unknown_calls", 0))
        self.retries = int(prior.get("retries", 0))
        self.tool_calls = int(prior.get("tool_calls", 0))

    # -- checks ---------------------------------------------------------------------------------
    def elapsed(self) -> float:
        return self._clock() - self.started_at

    def check_time(self) -> None:
        if self.elapsed() > self.limits.max_duration_seconds:
            raise BudgetExceeded("duration", f"exceeded {self.limits.max_duration_seconds}s")

    def research_calls_remaining(self) -> int:
        cap = int(self.limits.max_model_calls * self.limits.research_call_share)
        return max(0, cap - self.research_model_calls)

    def reserve_model_call(self, role: str) -> None:
        self.check_time()
        if self.model_calls >= self.limits.max_model_calls:
            raise BudgetExceeded("model_calls", f"{self.limits.max_model_calls} calls used")
        if role == "researcher" and self.research_calls_remaining() <= 0:
            raise BudgetExceeded("research_model_calls", "research share of the model-call budget used")
        if (
            self.limits.max_total_tokens is not None
            and self.input_tokens + self.output_tokens >= self.limits.max_total_tokens
        ):
            raise BudgetExceeded("tokens", f"{self.limits.max_total_tokens} tokens used")
        if (
            self.limits.max_estimated_cost_usd is not None
            and self.cost_usd >= self.limits.max_estimated_cost_usd
        ):
            raise BudgetExceeded(
                "estimated_cost", f"${self.limits.max_estimated_cost_usd:.2f} estimated spend reached"
            )
        self.model_calls += 1
        if role == "researcher":
            self.research_model_calls += 1

    def record_usage(self, record: CallRecord) -> None:
        if record.input_tokens is None or record.output_tokens is None:
            if record.success:
                self.tokens_unknown_calls += 1
        else:
            self.input_tokens += record.input_tokens
            self.output_tokens += record.output_tokens
        if record.cost_estimate_usd is None:
            if record.success:
                self.cost_unknown_calls += 1
        else:
            self.cost_usd += record.cost_estimate_usd

    def gate_tool(self, tool: str) -> None:
        self.check_time()
        if tool == "web_search":
            if self.search_requests >= self.limits.max_search_requests:
                raise BudgetExceeded("search_requests", f"{self.limits.max_search_requests} searches used")
            self.search_requests += 1
        elif tool == "fetch_page":
            self.fetches += 1
        self.tool_calls += 1

    def snapshot(self) -> dict[str, float | int | None]:
        """Usage summary. Token/cost totals are None when *any* call lacked provider-reported data."""
        tokens_known = self.tokens_unknown_calls == 0
        cost_known = self.cost_unknown_calls == 0 and self.model_calls > 0
        return {
            "model_calls": self.model_calls,
            "research_model_calls": self.research_model_calls,
            "search_requests": self.search_requests,
            "fetches": self.fetches,
            "tool_calls": self.tool_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "tokens_complete": tokens_known,
            "tokens_unknown_calls": self.tokens_unknown_calls,
            "cost_usd": round(self.cost_usd, 6) if cost_known else None,
            "cost_partial_usd": round(self.cost_usd, 6),
            "cost_unknown_calls": self.cost_unknown_calls,
            "retries": self.retries,
            "elapsed_seconds": round(self.elapsed(), 2),
        }
