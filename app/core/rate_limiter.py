import time
from collections.abc import Callable
from dataclasses import dataclass

from app.core.store import Store

WINDOW_SECONDS = 60


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    reset_seconds: int


class RateLimiter:
    """Fixed-window limiter: at most `limit` requests per key per clock minute.

    Simple and cheap (one counter per key per minute). A client can burst up to twice
    the limit across a window boundary; a sliding window would remove that.
    """

    def __init__(self, store: Store, clock: Callable[[], float] = time.time) -> None:
        self._store = store
        self._clock = clock

    async def check(self, api_key_id: int, limit: int) -> RateLimitResult:
        now = self._clock()
        window = int(now // WINDOW_SECONDS)
        count = await self._store.incr(f"rl:{api_key_id}:{window}", WINDOW_SECONDS + 1)
        reset = max(1, WINDOW_SECONDS - int(now % WINDOW_SECONDS))
        return RateLimitResult(count <= limit, limit, max(0, limit - count), reset)
