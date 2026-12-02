"""Sliding-window rate limiting.

* :class:`SlidingWindowLimiter` counts in process memory, so each API replica has its own budget.
  It is used in development, in tests, and as the fallback.
* :class:`RedisSlidingWindowLimiter` shares one budget across every API replica through Redis
  (a sorted set per key, updated atomically by a Lua script). If Redis fails, it falls back to
  its in-process limiter instead of failing open, so brute-force protection never disappears.
"""

from __future__ import annotations

import time
import uuid
from collections import deque
from typing import Any, Protocol

from app.core.logging import get_logger

log = get_logger("ratelimit")


class RateLimiter(Protocol):
    async def hit(self, key: str) -> bool:
        """Record a hit; return False when the key is over its limit."""
        ...

    async def reset(self, key: str) -> None: ...


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float, max_keys: int = 50_000) -> None:
        self.limit = limit
        self.window = window_seconds
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}

    async def hit(self, key: str) -> bool:
        return self.hit_sync(key)

    async def reset(self, key: str) -> None:
        self._hits.pop(key, None)

    def hit_sync(self, key: str) -> bool:
        now = time.monotonic()
        q = self._hits.get(key)
        if q is None:
            if len(self._hits) >= self.max_keys:
                self._evict(now)
            q = self._hits[key] = deque()
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True

    def _evict(self, now: float) -> None:
        for key in [k for k, q in self._hits.items() if not q or now - q[-1] > self.window]:
            self._hits.pop(key, None)
        if len(self._hits) >= self.max_keys:  # still full: drop oldest-touched half
            for key in list(self._hits)[: self.max_keys // 2]:
                self._hits.pop(key, None)


# KEYS[1] = bucket; ARGV = now_ms, window_ms, limit, member. Returns 1 if allowed, 0 if limited.
# Redis TIME is not used so the script stays deterministic; API replicas share NTP-synced clocks.
_HIT_SCRIPT = """
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then
  return 0
end
redis.call('ZADD', KEYS[1], now, ARGV[4])
redis.call('PEXPIRE', KEYS[1], window)
return 1
"""


class RedisSlidingWindowLimiter:
    def __init__(
        self,
        redis: Any,
        name: str,
        limit: int,
        window_seconds: float,
        *,
        fallback: SlidingWindowLimiter | None = None,
    ) -> None:
        self._redis = redis
        self._prefix = f"nexus:ratelimit:{name}:"
        self.limit = limit
        self._window_ms = int(window_seconds * 1000)
        self._fallback = fallback or SlidingWindowLimiter(limit, window_seconds)
        self._script = redis.register_script(_HIT_SCRIPT)

    async def hit(self, key: str) -> bool:
        member = f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
        try:
            allowed = await self._script(
                keys=[self._prefix + key],
                args=[int(time.time() * 1000), self._window_ms, self.limit, member],
            )
        except Exception as exc:  # any Redis failure: keep limiting locally
            log.warning("ratelimit_redis_unavailable", error=type(exc).__name__)
            return self._fallback.hit_sync(key)
        return bool(int(allowed))

    async def reset(self, key: str) -> None:
        await self._fallback.reset(key)
        try:
            await self._redis.delete(self._prefix + key)
        except Exception as exc:
            log.warning("ratelimit_redis_unavailable", error=type(exc).__name__)
