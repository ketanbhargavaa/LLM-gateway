import logging

import httpx

from app.config import Settings
from app.core.circuit_breaker import CircuitBreaker
from app.core.router import Router
from app.providers.base import Provider
from app.providers.mock_provider import MockProvider
from app.providers.openai_compat import OpenAICompatibleProvider

logger = logging.getLogger("gateway.factory")

KNOWN = ("openai", "gemini", "grok")


def build_providers(settings: Settings, client: httpx.AsyncClient) -> list[Provider]:
    names = settings.provider_names
    unknown = [n for n in names if n not in KNOWN]
    if unknown:
        raise ValueError(f"Unknown provider(s) in PROVIDER_ORDER: {', '.join(unknown)}")

    if settings.provider_mode == "mock":
        return [
            MockProvider(
                f"mock-{name}",
                latency_ms=settings.mock_latency_ms,
                failure_rate=settings.mock_primary_failure_rate if i == 0 else 0.0,
            )
            for i, name in enumerate(names)
        ]

    live = {
        "openai": (settings.openai_api_key, settings.openai_base_url, settings.openai_model),
        "gemini": (settings.gemini_api_key, settings.gemini_base_url, settings.gemini_model),
        "grok": (settings.xai_api_key, settings.xai_base_url, settings.xai_model),
    }
    providers: list[Provider] = []
    for name in names:
        key, base_url, model = live[name]
        if key is None:
            logger.warning("provider %s skipped: no API key set", name)
            continue
        if not model:
            raise ValueError(
                f"API key for {name} is set but its model is not. "
                f"Set {'XAI' if name == 'grok' else name.upper()}_MODEL in your .env."
            )
        providers.append(
            OpenAICompatibleProvider(
                name,
                base_url=base_url,
                api_key=key.get_secret_value(),
                model=model,
                client=client,
                timeout=settings.provider_timeout_seconds,
            )
        )
    if not providers:
        raise ValueError("PROVIDER_MODE=live but no provider has an API key configured")
    return providers


def build_router(settings: Settings, client: httpx.AsyncClient) -> Router:
    return Router(
        build_providers(settings, client),
        breaker_factory=lambda: CircuitBreaker(
            failure_threshold=settings.breaker_failure_threshold,
            cooldown_seconds=settings.breaker_cooldown_seconds,
        ),
        timeout_seconds=settings.provider_timeout_seconds,
    )
