"""Bounded exponential backoff with full jitter, honouring provider Retry-After guidance."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.providers.base import ErrorKind, ProviderError

Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 20.0
    max_retry_after: float = 60.0

    def should_retry(self, error: ProviderError, attempt: int) -> bool:
        """``attempt`` is 1-based: the number of attempts already made."""
        return error.retryable and attempt < self.max_attempts

    def delay(self, error: ProviderError, attempt: int, rng: random.Random | None = None) -> float:
        if error.kind == ErrorKind.RATE_LIMITED and error.retry_after is not None:
            return min(error.retry_after, self.max_retry_after)
        cap = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        return (rng or random).uniform(0, cap)  # noqa: S311 - jitter, not cryptographic


async def with_retries[T](
    fn: Callable[[], Awaitable[T]],
    policy: RetryPolicy,
    *,
    sleep: Sleep = asyncio.sleep,
    on_retry: Callable[[ProviderError, int, float], None] | None = None,
) -> T:
    attempt = 0
    while True:
        attempt += 1
        try:
            return await fn()
        except ProviderError as err:
            if not policy.should_retry(err, attempt):
                raise
            wait = policy.delay(err, attempt)
            if on_retry is not None:
                on_retry(err, attempt, wait)
            await sleep(wait)
