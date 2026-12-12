import asyncio
import contextlib

from sqlalchemy.exc import SQLAlchemyError

from app.core.circuit_breaker import CircuitBreaker
from app.core.router import Router
from app.core.store import MemoryStore, RedisStore
from app.core.usage import record_usage
from app.db.session import create_engine
from app.providers.base import Provider
from app.providers.mock_provider import MockProvider
from app.schemas import ChatCompletionRequest, ChatMessage, message_text

REQUEST = ChatCompletionRequest(messages=[ChatMessage(role="user", content="hi")])


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


class Exploding(Provider):
    name = "exploding"

    async def complete(self, request):
        raise RuntimeError("boom")


async def test_unexpected_exception_counts_as_a_failure_and_falls_back():
    router = Router(
        [Exploding(), MockProvider("ok")], breaker_factory=lambda: CircuitBreaker(2, 60)
    )
    result = await router.complete(REQUEST)
    assert result.provider == "ok"
    assert result.attempts[0].outcome == "failed"
    assert router.breakers["exploding"].consecutive_failures == 1


async def test_cancelling_a_probe_request_releases_the_half_open_probe():
    clock = Clock()
    slow = MockProvider("slow", failure_rate=1.0)
    router = Router(
        [slow, MockProvider("backup")],
        breaker_factory=lambda: CircuitBreaker(1, 10, clock=clock),
    )
    await router.complete(REQUEST)  # trips the breaker
    clock.now = 11
    slow.set_down(False)
    slow.latency_ms = 5_000

    task = asyncio.create_task(router.complete(REQUEST))  # becomes the half-open probe
    await asyncio.sleep(0.05)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task

    # If the cancelled probe were never released, the breaker would refuse forever.
    assert router.breakers["slow"].allow_request()


async def test_memory_store_sweeps_expired_entries_so_memory_cannot_grow_forever():
    clock = Clock()
    store = MemoryStore(clock=clock)
    for i in range(10_001):
        await store.set(f"k{i}", "v", ttl_seconds=1)
    clock.now = 5
    await store.incr("fresh", 60)  # crossing the size limit triggers the sweep
    assert len(store._data) == 1


async def test_memory_store_aclose_clears_everything():
    store = MemoryStore()
    await store.set("k", "v", 60)
    await store.aclose()
    assert await store.get("k") is None


async def test_redis_store_waits_for_a_connection_instead_of_erroring_and_has_timeouts():
    store = RedisStore.from_url("redis://127.0.0.1:1/0", max_connections=7, timeout_seconds=0.5)
    pool = store._r.connection_pool  # connects lazily, so no server is needed
    assert type(pool).__name__ == "BlockingConnectionPool"
    assert pool.max_connections == 7
    assert pool.connection_kwargs["socket_timeout"] == 0.5
    assert pool.connection_kwargs["socket_connect_timeout"] == 0.5
    await store.aclose()


class FailingSession:
    def __init__(self):
        self.rolled_back = False

    def add(self, row):
        pass

    async def commit(self):
        raise SQLAlchemyError("database is down")

    async def rollback(self):
        self.rolled_back = True


async def test_a_usage_logging_failure_never_fails_the_request():
    session = FailingSession()
    await record_usage(session, api_key_id=1, provider="p", model="m")  # must not raise
    assert session.rolled_back


async def test_non_memory_engine_is_created(tmp_path):
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path}/x.db")
    await engine.dispose()


def test_message_text_handles_missing_and_list_content():
    assert message_text(ChatMessage(role="assistant", content=None)) == ""
    parts = [
        {"type": "text", "text": "hello"},
        {"type": "image_url", "image_url": {"url": "http://x"}},
        {"type": "text", "text": "world"},
    ]
    assert message_text(ChatMessage(role="user", content=parts)) == "hello world"
