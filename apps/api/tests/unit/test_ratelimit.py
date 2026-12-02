"""Rate limiting: the in-process limiter, the shared Redis limiter, and its fallback when Redis fails.

The Redis tests need a server: set NEXUS_TEST_REDIS_URL (CI does). They are skipped otherwise.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest

from app.core.ratelimit import RedisSlidingWindowLimiter, SlidingWindowLimiter

REDIS_URL = os.environ.get("NEXUS_TEST_REDIS_URL")


async def test_in_process_limit_and_reset() -> None:
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60)
    assert await limiter.hit("k")
    assert await limiter.hit("k")
    assert not await limiter.hit("k")
    assert await limiter.hit("other")
    await limiter.reset("k")
    assert await limiter.hit("k")


class _BrokenRedis:
    """Every command fails, like a Redis that is down."""

    def register_script(self, _script: str) -> Any:
        async def run(**_kw: Any) -> int:
            raise ConnectionError("redis down")

        return run

    async def delete(self, *_keys: str) -> int:
        raise ConnectionError("redis down")


async def test_redis_outage_falls_back_to_local_limit_not_fail_open() -> None:
    limiter = RedisSlidingWindowLimiter(_BrokenRedis(), "t", limit=2, window_seconds=60)
    assert await limiter.hit("ip")
    assert await limiter.hit("ip")
    assert not await limiter.hit("ip")  # still limited although Redis is unreachable
    await limiter.reset("ip")  # must not raise
    assert await limiter.hit("ip")


@pytest.fixture
async def redis_client() -> AsyncIterator[Any]:
    if not REDIS_URL:
        pytest.skip("NEXUS_TEST_REDIS_URL is not set")
    from redis.asyncio import Redis

    client = Redis.from_url(REDIS_URL)
    yield client
    await client.aclose()


async def test_redis_budget_is_shared_between_replicas(redis_client: Any) -> None:
    name = f"test-{uuid.uuid4().hex}"
    replica_a = RedisSlidingWindowLimiter(redis_client, name, limit=3, window_seconds=60)
    replica_b = RedisSlidingWindowLimiter(redis_client, name, limit=3, window_seconds=60)
    results = [await replica_a.hit("ip"), await replica_b.hit("ip"), await replica_a.hit("ip")]
    assert results == [True, True, True]
    assert not await replica_b.hit("ip")  # one budget across replicas, not 3 each
    ttl = await redis_client.pttl(f"nexus:ratelimit:{name}:ip")
    assert 0 < ttl <= 60_000  # idle buckets expire on their own
    await replica_b.reset("ip")
    assert await replica_a.hit("ip")


async def test_redis_concurrent_hits_never_exceed_limit(redis_client: Any) -> None:
    limiter = RedisSlidingWindowLimiter(redis_client, f"test-{uuid.uuid4().hex}", limit=5, window_seconds=60)
    results = await asyncio.gather(*(limiter.hit("burst") for _ in range(40)))
    assert sum(results) == 5


async def test_redis_window_slides(redis_client: Any) -> None:
    limiter = RedisSlidingWindowLimiter(redis_client, f"test-{uuid.uuid4().hex}", limit=1, window_seconds=0.3)
    assert await limiter.hit("k")
    assert not await limiter.hit("k")
    await asyncio.sleep(0.4)
    assert await limiter.hit("k")
