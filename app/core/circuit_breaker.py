import time
from collections.abc import Callable
from enum import StrEnum


class State(StrEnum):
    CLOSED = "closed"  # normal: requests flow
    OPEN = "open"  # provider is failing: skip it until the cooldown ends
    HALF_OPEN = "half_open"  # cooldown over: let one probe request through


class CircuitBreaker:
    """Stops calling a failing provider for a cooldown period.

    Runs on a single asyncio event loop and has no awaits inside, so no locking is needed.
    """

    def __init__(
        self,
        failure_threshold: int = 3,
        cooldown_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock
        self._state = State.CLOSED
        self._failures = 0
        self._opened_at = 0.0
        self._probe_in_flight = False

    @property
    def state(self) -> State:
        return self._state

    @property
    def consecutive_failures(self) -> int:
        return self._failures

    def allow_request(self) -> bool:
        if self._state is State.CLOSED:
            return True
        if self._state is State.OPEN:
            if self._clock() - self._opened_at < self.cooldown_seconds:
                return False
            self._state = State.HALF_OPEN
            self._probe_in_flight = True
            return True
        # HALF_OPEN: only one probe at a time
        if self._probe_in_flight:
            return False
        self._probe_in_flight = True
        return True

    def record_success(self) -> None:
        self._state = State.CLOSED
        self._failures = 0
        self._probe_in_flight = False

    def record_failure(self) -> None:
        self._probe_in_flight = False
        if self._state is State.HALF_OPEN:
            self._trip()
            return
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._trip()

    def release_probe(self) -> None:
        """The probe ended without a verdict (client error or cancellation)."""
        self._probe_in_flight = False

    def _trip(self) -> None:
        self._state = State.OPEN
        self._opened_at = self._clock()
