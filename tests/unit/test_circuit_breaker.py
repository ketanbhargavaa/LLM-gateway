from app.core.circuit_breaker import CircuitBreaker, State


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make(threshold: int = 3, cooldown: float = 10.0) -> tuple[CircuitBreaker, FakeClock]:
    clock = FakeClock()
    return CircuitBreaker(threshold, cooldown, clock=clock), clock


def test_starts_closed_and_allows_requests():
    breaker, _ = make()
    assert breaker.state is State.CLOSED
    assert breaker.allow_request()


def test_opens_after_threshold_failures():
    breaker, _ = make(threshold=3)
    for _ in range(2):
        breaker.record_failure()
    assert breaker.state is State.CLOSED
    breaker.record_failure()
    assert breaker.state is State.OPEN
    assert not breaker.allow_request()


def test_success_resets_failure_count():
    breaker, _ = make(threshold=3)
    breaker.record_failure()
    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.state is State.CLOSED


def test_stays_open_until_cooldown_passes():
    breaker, clock = make(threshold=1, cooldown=10)
    breaker.record_failure()
    clock.advance(9.9)
    assert not breaker.allow_request()
    clock.advance(0.2)
    assert breaker.allow_request()
    assert breaker.state is State.HALF_OPEN


def test_half_open_allows_only_one_probe():
    breaker, clock = make(threshold=1, cooldown=10)
    breaker.record_failure()
    clock.advance(11)
    assert breaker.allow_request()
    assert not breaker.allow_request()


def test_probe_success_closes_breaker():
    breaker, clock = make(threshold=1, cooldown=10)
    breaker.record_failure()
    clock.advance(11)
    breaker.allow_request()
    breaker.record_success()
    assert breaker.state is State.CLOSED
    assert breaker.allow_request()


def test_probe_failure_reopens_breaker_and_restarts_cooldown():
    breaker, clock = make(threshold=1, cooldown=10)
    breaker.record_failure()
    clock.advance(11)
    breaker.allow_request()
    breaker.record_failure()
    assert breaker.state is State.OPEN
    clock.advance(5)
    assert not breaker.allow_request()


def test_released_probe_lets_another_probe_through():
    breaker, clock = make(threshold=1, cooldown=10)
    breaker.record_failure()
    clock.advance(11)
    assert breaker.allow_request()
    breaker.release_probe()
    assert breaker.allow_request()
