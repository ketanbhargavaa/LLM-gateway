import logging
import time

from fastapi import APIRouter, Response

from app.config import Settings
from app.core.cache import CachedResponse, ResponseCache
from app.core.rate_limiter import RateLimiter
from app.core.router import SKIPPED, AllProvidersFailed
from app.core.usage import month_spend_microusd, record_usage
from app.dependencies import (
    ApiKeyDep,
    CacheDep,
    PricingDep,
    RateLimiterDep,
    RouterDep,
    SessionDep,
    SettingsDep,
)
from app.errors import GatewayError
from app.providers.base import ProviderError
from app.schemas import ChatCompletionRequest, ChatCompletionResponse

logger = logging.getLogger("gateway.chat")
router = APIRouter(prefix="/v1", tags=["chat"])


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _is_cacheable(body: ChatCompletionRequest, settings: Settings) -> bool:
    return settings.cache_enabled and (settings.cache_mode == "all" or body.temperature == 0)


async def _enforce_rate_limit(
    limiter: RateLimiter, api_key_id: int, limit: int, response: Response
) -> None:
    try:
        result = await limiter.check(api_key_id, limit)
    except Exception:  # fail open: a broken Redis must not take the whole gateway down
        logger.exception("rate limiter unavailable; allowing the request")
        return
    headers = {
        "X-RateLimit-Limit": str(result.limit),
        "X-RateLimit-Remaining": str(result.remaining),
        "X-RateLimit-Reset": str(result.reset_seconds),
    }
    if not result.allowed:
        raise GatewayError(
            429,
            f"Rate limit of {result.limit} requests per minute exceeded.",
            "rate_limit_error",
            "rate_limit_exceeded",
            headers={**headers, "Retry-After": str(result.reset_seconds)},
        )
    response.headers.update(headers)


async def _cache_get(cache: ResponseCache, key: str) -> CachedResponse | None:
    try:
        return await cache.get(key)
    except Exception:  # fail open: treat as a miss
        logger.exception("cache read failed; continuing without cache")
        return None


async def _cache_set(
    cache: ResponseCache, key: str, provider: str, response: ChatCompletionResponse
) -> None:
    try:
        await cache.set(key, provider, response)
    except Exception:
        logger.exception("cache write failed; continuing")


@router.post("/chat/completions", response_model=ChatCompletionResponse)
async def chat_completions(
    body: ChatCompletionRequest,
    response: Response,
    api_key: ApiKeyDep,
    session: SessionDep,
    gateway_router: RouterDep,
    limiter: RateLimiterDep,
    cache: CacheDep,
    pricing: PricingDep,
    settings: SettingsDep,
) -> ChatCompletionResponse:
    started = time.perf_counter()
    key_id = api_key.id

    if body.stream:
        raise GatewayError(
            400, "Streaming is not supported yet.", "invalid_request_error", "stream_not_supported"
        )

    await _enforce_rate_limit(limiter, key_id, api_key.rate_limit_per_minute, response)

    budget = api_key.monthly_budget_microusd
    if budget is not None and await month_spend_microusd(session, key_id) >= budget:
        raise GatewayError(
            429,
            "Monthly budget exhausted for this API key.",
            "insufficient_quota",
            "budget_exceeded",
        )

    cache_key = ResponseCache.key_for(key_id, body) if _is_cacheable(body, settings) else None
    response.headers["X-Gateway-Cache"] = "MISS" if cache_key else "BYPASS"

    if cache_key is not None:
        hit = await _cache_get(cache, cache_key)
        if hit is not None:
            response.headers["X-Gateway-Cache"] = "HIT"
            response.headers["X-Gateway-Provider"] = hit.provider
            usage = hit.response.usage
            await record_usage(
                session,
                api_key_id=key_id,
                provider=hit.provider,
                model=hit.response.model,
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                cost_microusd=0,  # nothing was sent upstream, so it costs nothing
                cached=True,
                latency_ms=_elapsed_ms(started),
            )
            return hit.response

    try:
        result = await gateway_router.complete(body)
    except ProviderError as exc:  # only non-retryable ones reach here: the request is bad
        await record_usage(
            session,
            api_key_id=key_id,
            provider=exc.provider,
            model=None,
            status="error",
            latency_ms=_elapsed_ms(started),
        )
        raise GatewayError(
            413 if exc.status_code == 413 else 400,
            str(exc),
            "invalid_request_error",
            "rejected_by_provider",
        ) from exc
    except AllProvidersFailed as exc:
        await record_usage(
            session,
            api_key_id=key_id,
            provider=None,
            model=None,
            status="error",
            latency_ms=_elapsed_ms(started),
        )
        all_skipped = all(a.outcome == SKIPPED for a in exc.attempts)
        raise GatewayError(
            503 if all_skipped else 502,
            "All providers failed or are temporarily unavailable.",
            "provider_unavailable",
            "all_providers_failed",
            attempts=[{"provider": a.provider, "outcome": a.outcome} for a in exc.attempts],
        ) from exc

    usage = result.response.usage
    cost, _ = pricing.cost_microusd(
        result.response.model, usage.prompt_tokens, usage.completion_tokens
    )
    await record_usage(
        session,
        api_key_id=key_id,
        provider=result.provider,
        model=result.response.model,
        prompt_tokens=usage.prompt_tokens,
        completion_tokens=usage.completion_tokens,
        cost_microusd=cost,
        latency_ms=_elapsed_ms(started),
    )
    if cache_key is not None:
        await _cache_set(cache, cache_key, result.provider, result.response)

    response.headers["X-Gateway-Provider"] = result.provider
    response.headers["X-Gateway-Attempts"] = str(len(result.attempts))
    return result.response
