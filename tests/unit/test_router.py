import pytest

from app.core.circuit_breaker import CircuitBreaker, State
from app.core.router import FAILED, SKIPPED, SUCCESS, TIMEOUT, AllProvidersFailed, Router
from app.providers.base import Provider, ProviderError
from app.providers.mock_provider import MockProvider
from app.schemas import ChatCompletionRequest, ChatMessage

REQUEST = ChatCompletionRequest(messages=[ChatMessage(role="user", content="hi")])


class BadRequestProvider(Provider):
    name = "strict"

    async def complete(self, request):
        raise ProviderError("bad request", provider=self.name, retryable=False, status_code=400)


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def make_router(providers, threshold=2, cooldown=10.0, clock=None, timeout=5.0) -> Router:
    kwargs = {"clock": clock} if clock else {}
    return Router(
        providers,
        breaker_factory=lambda: CircuitBreaker(threshold, cooldown, **kwargs),
        timeout_seconds=timeout,
    )


async def test_uses_first_provider_when_healthy():
    a, b = MockProvider("a"), MockProvider("b")
    result = await make_router([a, b]).complete(REQUEST)
    assert result.provider == "a"
    assert [x.outcome for x in result.attempts] == [SUCCESS]
    assert b.calls == 0


async def test_falls_back_when_first_provider_fails():
    a, b = MockProvider("a", failure_rate=1.0), MockProvider("b")
    router = make_router([a, b])
    result = await router.complete(REQUEST)
    assert result.provider == "b"
    assert [x.outcome for x in result.attempts] == [FAILED, SUCCESS]
    assert router.breakers["a"].consecutive_failures == 1


async def test_breaker_opens_and_failing_provider_is_no_longer_called():
    a, b = MockProvider("a", failure_rate=1.0), MockProvider("b")
    router = make_router([a, b], threshold=2)
    for _ in range(5):
        await router.complete(REQUEST)
    assert router.breakers["a"].state is State.OPEN
    assert a.calls == 2  # only the calls before the breaker opened
    assert b.calls == 5


async def test_all_providers_failing_raises_with_attempts():
    router = make_router([MockProvider("a", failure_rate=1.0), MockProvider("b", failure_rate=1.0)])
    with pytest.raises(AllProvidersFailed) as info:
        await router.complete(REQUEST)
    assert [x.provider for x in info.value.attempts] == ["a", "b"]


async def test_all_open_breakers_are_skipped():
    router = make_router(
        [MockProvider("a", failure_rate=1.0), MockProvider("b", failure_rate=1.0)], threshold=1
    )
    with pytest.raises(AllProvidersFailed):
        await router.complete(REQUEST)
    with pytest.raises(AllProvidersFailed) as info:
        await router.complete(REQUEST)
    assert {x.outcome for x in info.value.attempts} == {SKIPPED}


async def test_non_retryable_error_does_not_fall_back_or_trip_breaker():
    strict, b = BadRequestProvider(), MockProvider("b")
    router = make_router([strict, b])
    with pytest.raises(ProviderError):
        await router.complete(REQUEST)
    assert b.calls == 0
    assert router.breakers["strict"].consecutive_failures == 0


async def test_slow_provider_times_out_and_falls_back():
    slow, b = MockProvider("slow", latency_ms=300), MockProvider("b")
    result = await make_router([slow, b], timeout=0.05).complete(REQUEST)
    assert result.provider == "b"
    assert result.attempts[0].outcome == TIMEOUT


async def test_provider_recovers_after_cooldown():
    clock = Clock()
    a, b = MockProvider("a", failure_rate=1.0), MockProvider("b")
    router = make_router([a, b], threshold=1, cooldown=10, clock=clock)

    assert (await router.complete(REQUEST)).provider == "b"
    assert router.breakers["a"].state is State.OPEN

    a.set_down(False)
    clock.now = 11
    result = await router.complete(REQUEST)
    assert result.provider == "a"
    assert router.breakers["a"].state is State.CLOSED


async def test_probe_failure_after_cooldown_reopens_breaker():
    clock = Clock()
    a, b = MockProvider("a", failure_rate=1.0), MockProvider("b")
    router = make_router([a, b], threshold=1, cooldown=10, clock=clock)

    await router.complete(REQUEST)
    clock.now = 11
    result = await router.complete(REQUEST)  # probe hits a, fails, falls back to b
    assert result.provider == "b"
    assert router.breakers["a"].state is State.OPEN


def test_router_requires_providers():
    with pytest.raises(ValueError):
        Router([])
