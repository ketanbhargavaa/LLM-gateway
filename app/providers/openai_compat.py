import httpx

from app.providers.base import Provider, ProviderError
from app.schemas import ChatCompletionRequest, ChatCompletionResponse

# The request itself is invalid, so another provider would reject it as well.
# Everything else (429, 5xx, 401/403 from a bad key, ...) is a provider-side problem.
NON_RETRYABLE_STATUS = {400, 404, 413, 422}


class OpenAICompatibleProvider(Provider):
    """Adapter for any API that speaks the OpenAI chat-completions format.

    OpenAI, Gemini (OpenAI-compatibility endpoint) and xAI Grok all do, so one class
    covers all three. Only the base URL, API key and model name differ.
    """

    def __init__(
        self,
        name: str,
        *,
        base_url: str,
        api_key: str,
        model: str,
        client: httpx.AsyncClient,
        timeout: float = 30.0,
    ) -> None:
        self.name = name
        self.model = model
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._api_key = api_key
        self._client = client
        self._timeout = timeout

    async def complete(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        payload = request.model_dump(exclude_none=True, exclude={"stream"})
        payload["model"] = self.model  # each provider uses its own configured model

        try:
            resp = await self._client.post(
                self._url,
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.name}: request timed out", provider=self.name) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"{self.name}: network error ({type(exc).__name__})", provider=self.name
            ) from exc

        if resp.status_code >= 400:
            # Never put the response body or headers in the message: they can echo secrets.
            raise ProviderError(
                f"{self.name}: upstream returned HTTP {resp.status_code}",
                provider=self.name,
                retryable=resp.status_code not in NON_RETRYABLE_STATUS,
                status_code=resp.status_code,
            )

        try:
            return ChatCompletionResponse.model_validate(resp.json())
        except ValueError as exc:  # invalid JSON or unexpected shape
            raise ProviderError(
                f"{self.name}: invalid response from upstream", provider=self.name
            ) from exc
