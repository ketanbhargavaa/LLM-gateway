import hashlib
import json
from dataclasses import dataclass

from app.core.store import Store
from app.schemas import ChatCompletionRequest, ChatCompletionResponse


@dataclass
class CachedResponse:
    provider: str
    response: ChatCompletionResponse


class ResponseCache:
    """Exact-match response cache, kept separate for every API key."""

    def __init__(self, store: Store, ttl_seconds: int) -> None:
        self._store = store
        self._ttl = ttl_seconds

    @staticmethod
    def key_for(api_key_id: int, request: ChatCompletionRequest) -> str:
        canonical = json.dumps(
            {"key": api_key_id, "request": request.model_dump(mode="json", exclude_none=True)},
            sort_keys=True,
            separators=(",", ":"),
        )
        return "cache:" + hashlib.sha256(canonical.encode()).hexdigest()

    async def get(self, key: str) -> CachedResponse | None:
        raw = await self._store.get(key)
        if raw is None:
            return None
        try:
            data = json.loads(raw)
            return CachedResponse(
                data["provider"], ChatCompletionResponse.model_validate(data["response"])
            )
        except (ValueError, KeyError):  # corrupt entry: treat as a miss
            return None

    async def set(self, key: str, provider: str, response: ChatCompletionResponse) -> None:
        payload = json.dumps({"provider": provider, "response": response.model_dump(mode="json")})
        await self._store.set(key, payload, self._ttl)
