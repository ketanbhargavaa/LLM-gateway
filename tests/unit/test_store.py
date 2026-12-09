import fakeredis
import pytest

from app.core.store import MemoryStore, RedisStore


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture(params=["memory", "redis"])
def store(request):
    if request.param == "memory":
        return MemoryStore()
    return RedisStore(fakeredis.FakeAsyncRedis(decode_responses=True))


async def test_incr_counts_up_from_one(store):
    assert [await store.incr("k", 60) for _ in range(3)] == [1, 2, 3]


async def test_counters_are_independent(store):
    await store.incr("a", 60)
    assert await store.incr("b", 60) == 1


async def test_set_and_get(store):
    assert await store.get("missing") is None
    await store.set("k", "value", 60)
    assert await store.get("k") == "value"


async def test_ttl_is_set(store):
    assert await store.ttl("missing") == -2
    await store.incr("k", 60)
    assert 0 < await store.ttl("k") <= 60


async def test_memory_store_expires_keys():
    clock = Clock()
    store = MemoryStore(clock=clock)
    await store.set("k", "v", 10)
    await store.incr("c", 10)
    clock.now = 11
    assert await store.get("k") is None
    assert await store.incr("c", 10) == 1  # counter restarted after expiry


async def test_memory_store_keeps_the_original_expiry_when_incrementing():
    clock = Clock()
    store = MemoryStore(clock=clock)
    await store.incr("c", 10)
    clock.now = 9
    await store.incr("c", 10)
    clock.now = 10.5
    assert await store.get("c") is None
