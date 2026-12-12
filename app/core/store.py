"""Small key-value store used for rate-limit counters and the response cache.

RedisStore is for real deployments (shared between processes). MemoryStore needs no
server and is used when REDIS_URL is not set, but it is private to one process.
"""

import math
import time
from collections.abc import Callable
from typing import Protocol

import redis.asyncio as redis


class Store(Protocol):
    async def incr(self, key: str, ttl_seconds: int) -> int:
        """Increment a counter (starting at 1). The key expires ttl_seconds after creation."""

    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, ttl_seconds: int) -> None: ...

    async def ttl(self, key: str) -> int:
        """Seconds until the key expires, or -2 if it does not exist."""

    async def aclose(self) -> None: ...


class MemoryStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._data: dict[str, tuple[str, float]] = {}

    def _live(self, key: str) -> tuple[str, float] | None:
        item = self._data.get(key)
        if item is None:
            return None
        if item[1] <= self._clock():
            del self._data[key]
            return None
        return item

    def _sweep(self) -> None:
        if len(self._data) > 10_000:  # drop expired entries so memory cannot grow forever
            now = self._clock()
            self._data = {k: v for k, v in self._data.items() if v[1] > now}

    async def incr(self, key: str, ttl_seconds: int) -> int:
        self._sweep()
        item = self._live(key)
        if item is None:
            self._data[key] = ("1", self._clock() + ttl_seconds)
            return 1
        count = int(item[0]) + 1
        self._data[key] = (str(count), item[1])
        return count

    async def get(self, key: str) -> str | None:
        item = self._live(key)
        return item[0] if item else None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._sweep()
        self._data[key] = (value, self._clock() + ttl_seconds)

    async def ttl(self, key: str) -> int:
        item = self._live(key)
        return -2 if item is None else math.ceil(item[1] - self._clock())

    async def aclose(self) -> None:
        self._data.clear()


class RedisStore:
    def __init__(self, client: redis.Redis) -> None:
        self._r = client

    @classmethod
    def from_url(
        cls, url: str, *, max_connections: int = 100, timeout_seconds: float = 1.0
    ) -> "RedisStore":
        # BlockingConnectionPool makes extra callers wait for a free connection. The default
        # pool raises "Too many connections" instead, which would switch rate limiting off
        # (fail open) exactly when traffic is highest. The short timeouts stop a slow or hung
        # Redis from stalling every request.
        pool = redis.BlockingConnectionPool.from_url(
            url,
            decode_responses=True,
            max_connections=max_connections,
            timeout=timeout_seconds * 2,  # how long to wait for a free connection
            socket_timeout=timeout_seconds,
            socket_connect_timeout=timeout_seconds,
        )
        return cls(redis.Redis(connection_pool=pool))

    async def incr(self, key: str, ttl_seconds: int) -> int:
        # Create the key with its expiry first, so a crash can never leave a counter
        # without a TTL.
        await self._r.set(key, 0, ex=ttl_seconds, nx=True)
        return int(await self._r.incr(key))

    async def get(self, key: str) -> str | None:
        return await self._r.get(key)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        await self._r.set(key, value, ex=ttl_seconds)

    async def ttl(self, key: str) -> int:
        return int(await self._r.ttl(key))

    async def aclose(self) -> None:
        await self._r.aclose()
