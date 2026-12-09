import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from app.core.circuit_breaker import CircuitBreaker
from app.providers.base import Provider, ProviderError
from app.schemas import ChatCompletionRequest, ChatCompletionResponse

logger = logging.getLogger("gateway.router")

SUCCESS = "success"
FAILED = "failed"
TIMEOUT = "timeout"
SKIPPED = "skipped_circuit_open"


@dataclass
class Attempt:
    provider: str
    outcome: str
    error: str | None = None


@dataclass
class RoutingResult:
    response: ChatCompletionResponse
    provider: str
    attempts: list[Attempt] = field(default_factory=list)


class AllProvidersFailed(Exception):
    def __init__(self, attempts: list[Attempt]) -> None:
        super().__init__("all providers failed or are unavailable")
        self.attempts = attempts


class Router:
    """Tries providers in priority order and falls back when one fails."""

    def __init__(
        self,
        providers: list[Provider],
        *,
        breaker_factory: Callable[[], CircuitBreaker] = CircuitBreaker,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not providers:
            raise ValueError("Router needs at least one provider")
        self.providers = list(providers)
        self.breakers = {p.name: breaker_factory() for p in self.providers}
        self.timeout_seconds = timeout_seconds

    async def complete(self, request: ChatCompletionRequest) -> RoutingResult:
        attempts: list[Attempt] = []
        for provider in self.providers:
            breaker = self.breakers[provider.name]
            if not breaker.allow_request():
                attempts.append(Attempt(provider.name, SKIPPED))
                continue

            try:
                response = await asyncio.wait_for(
                    provider.complete(request), timeout=self.timeout_seconds
                )
            except ProviderError as exc:
                if not exc.retryable:
                    breaker.release_probe()  # the client's fault, not the provider's
                    raise
                breaker.record_failure()
                attempts.append(Attempt(provider.name, FAILED, str(exc)))
                logger.warning("provider %s failed: %s", provider.name, exc)
            except TimeoutError:
                breaker.record_failure()
                attempts.append(Attempt(provider.name, TIMEOUT, "timed out"))
                logger.warning("provider %s timed out", provider.name)
            except asyncio.CancelledError:
                breaker.release_probe()
                raise
            except Exception:
                breaker.record_failure()
                attempts.append(Attempt(provider.name, FAILED, "unexpected error"))
                logger.exception("provider %s raised an unexpected error", provider.name)
            else:
                breaker.record_success()
                attempts.append(Attempt(provider.name, SUCCESS))
                return RoutingResult(response, provider.name, attempts)

        raise AllProvidersFailed(attempts)
