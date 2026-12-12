"""Behaviour under many simultaneous requests, where races hide."""

import asyncio
import os

import fakeredis
import pytest

from app.core.circuit_breaker import CircuitBreaker, State
from app.core.rate_limiter import RateLimiter
from app.core.router import Router
from app.core.store import MemoryStore, RedisStore
from app.providers.mock_provider import MockProvider
from app.schemas import ChatCompletionRequest, ChatMessage

REQUEST = ChatCompletionRequest(messages=[ChatMessage(role="user", content="hi")])


def stores():
    yield "memory", MemoryStore()
    yield "fakeredis", RedisStore(fakeredis.FakeAsyncRedis(decode_responses=True))


@pytest.mark.parametrize(
    "name,store", list(stores()), ids=lambda v: v if isinstance(v, str) else ""
)
async def test_rate_limiter_lets_exactly_the_limit_through_under_concurrency(name, store):
    limiter = RateLimiter(store, clock=lambda: 600.0)
    results = await asyncio.gather(*[limiter.check(1, 25) for _ in range(300)])
    assert sum(r.allowed for r in results) == 25
    assert sorted(r.remaining for r in results)[0] == 0


@pytest.mark.skipif(not os.environ.get("TEST_REDIS_URL"), reason="needs a real Redis")
async def test_real_redis_incr_is_atomic_under_concurrency():
    store = RedisStore.from_url(os.environ["TEST_REDIS_URL"])
    counts = await asyncio.gather(*[store.incr("race", 30) for _ in range(500)])
    await store.aclose()
    assert sorted(counts) == list(range(1, 501))  # no lost or duplicated increments


async def test_only_one_probe_reaches_a_recovering_provider():
    now = [0.0]
    primary = MockProvider("primary", failure_rate=1.0, latency_ms=50)
    router = Router(
        [primary, MockProvider("backup")],
        breaker_factory=lambda: CircuitBreaker(1, 10, clock=lambda: now[0]),
    )
    await router.complete(REQUEST)  # opens the breaker
    primary.set_down(False)
    now[0] = 11  # cooldown over
    calls_before = primary.calls

    results = await asyncio.gather(*[router.complete(REQUEST) for _ in range(50)])

    assert len(results) == 50  # nobody failed
    assert primary.calls - calls_before == 1  # exactly one probe, not a stampede
    assert router.breakers["primary"].state is State.CLOSED


async def test_a_burst_before_the_breaker_opens_still_never_fails_a_client():
    """Characterisation: requests already in flight can all reach a failing provider before the
    breaker trips, so the provider may be called more than `threshold` times. What must hold is
    that every client still gets an answer and the breaker ends up open."""
    primary = MockProvider("primary", failure_rate=1.0, latency_ms=5)
    router = Router(
        [primary, MockProvider("backup")],
        breaker_factory=lambda: CircuitBreaker(3, 60),
    )
    results = await asyncio.gather(*[router.complete(REQUEST) for _ in range(100)])
    assert all(r.provider == "backup" for r in results)
    assert router.breakers["primary"].state is State.OPEN
    assert primary.calls >= 3
