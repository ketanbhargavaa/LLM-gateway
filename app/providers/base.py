from abc import ABC, abstractmethod

from app.schemas import ChatCompletionRequest, ChatCompletionResponse


class ProviderError(Exception):
    """A provider call failed.

    retryable=True  -> provider-side problem (timeout, 5xx, 429, bad key). The router
                       counts it against the circuit breaker and tries the next provider.
    retryable=False -> the request itself is bad (400, 422...). Another provider would
                       reject it too, so the router stops and reports it to the client.
    """

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        retryable: bool = True,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable
        self.status_code = status_code


class Provider(ABC):
    name: str

    @abstractmethod
    async def complete(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        """Send the request to the upstream model and return an OpenAI-style response."""
