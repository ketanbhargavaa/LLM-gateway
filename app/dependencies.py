import hmac
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.cache import ResponseCache
from app.core.keys import hash_key
from app.core.pricing import Pricing
from app.core.rate_limiter import RateLimiter
from app.core.router import Router
from app.db.models import ApiKey
from app.errors import GatewayError
from app.observability.metrics import Metrics


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_router(request: Request) -> Router:
    return request.app.state.router


def get_metrics(request: Request) -> Metrics:
    return request.app.state.metrics


def get_pricing(request: Request) -> Pricing:
    return request.app.state.pricing


def get_rate_limiter(request: Request) -> RateLimiter:
    return RateLimiter(request.app.state.store, request.app.state.clock)


def get_cache(request: Request) -> ResponseCache:
    return ResponseCache(request.app.state.store, request.app.state.settings.cache_ttl_seconds)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_settings)]
RouterDep = Annotated[Router, Depends(get_router)]
MetricsDep = Annotated[Metrics, Depends(get_metrics)]
PricingDep = Annotated[Pricing, Depends(get_pricing)]
RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
CacheDep = Annotated[ResponseCache, Depends(get_cache)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


_WWW_AUTH = {"WWW-Authenticate": "Bearer"}


async def authenticate(request: Request, session: SessionDep) -> ApiKey:
    token = _bearer_token(request)
    if token is None:
        raise GatewayError(
            401,
            "Missing API key. Send 'Authorization: Bearer <key>'.",
            "invalid_request_error",
            "missing_api_key",
            headers=_WWW_AUTH,
        )
    api_key = await session.scalar(
        select(ApiKey).where(ApiKey.key_hash == hash_key(token), ApiKey.is_active.is_(True))
    )
    if api_key is None:
        raise GatewayError(
            401, "Invalid API key.", "invalid_request_error", "invalid_api_key", headers=_WWW_AUTH
        )
    return api_key


async def require_admin(request: Request, settings: SettingsDep) -> None:
    if settings.admin_api_key is None:
        raise GatewayError(
            503,
            "Admin API is disabled: ADMIN_API_KEY is not set.",
            "gateway_error",
            "admin_disabled",
        )
    token = _bearer_token(request)
    expected = settings.admin_api_key.get_secret_value()
    if token is None or not hmac.compare_digest(token.encode(), expected.encode()):
        raise GatewayError(
            401,
            "Invalid admin key.",
            "invalid_request_error",
            "invalid_admin_key",
            headers=_WWW_AUTH,
        )


ApiKeyDep = Annotated[ApiKey, Depends(authenticate)]
AdminDep = Depends(require_admin)
