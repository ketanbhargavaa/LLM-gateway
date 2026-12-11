import asyncio
import random
import uuid

from app.providers.base import Provider, ProviderError
from app.schemas import (
    AssistantMessage,
    ChatCompletionRequest,
    ChatCompletionResponse,
    Choice,
    Usage,
    message_text,
)


class MockProvider(Provider):
    """Fake provider with adjustable latency and failure rate.

    Used for tests, load tests and the outage demo, so no API credits are spent.
    """

    def __init__(
        self,
        name: str,
        *,
        latency_ms: int = 0,
        failure_rate: float = 0.0,
        seed: int | None = None,
    ) -> None:
        self.name = name
        self.latency_ms = latency_ms
        self.failure_rate = failure_rate
        self.calls = 0
        self._rng = random.Random(seed)

    def set_down(self, down: bool = True) -> None:
        self.failure_rate = 1.0 if down else 0.0

    async def complete(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        self.calls += 1
        if self.latency_ms:
            # +/-30% jitter so latency graphs look like a real service, not a flat line
            jitter = 1 + self._rng.uniform(-0.3, 0.3)
            await asyncio.sleep(self.latency_ms * jitter / 1000)
        if self.failure_rate > 0 and self._rng.random() < self.failure_rate:
            raise ProviderError(
                f"{self.name}: simulated outage", provider=self.name, status_code=503
            )

        last_user = next(
            (message_text(m) for m in reversed(request.messages) if m.role == "user"), ""
        )
        text = f"[{self.name}] You said: {last_user}"
        prompt_tokens = sum(len(message_text(m).split()) for m in request.messages)
        completion_tokens = len(text.split())
        return ChatCompletionResponse(
            id=f"mock-{uuid.uuid4().hex[:12]}",
            model=f"{self.name}-model",
            choices=[Choice(message=AssistantMessage(content=text), finish_reason="stop")],
            usage=Usage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
        )
