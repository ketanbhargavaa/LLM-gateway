from datetime import UTC, datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.keys import generate_key, hash_key, key_display_prefix
from app.core.usage import month_start, usage_totals
from app.db.models import ApiKey
from app.dependencies import AdminDep, RouterDep, SessionDep, SettingsDep
from app.errors import GatewayError
from app.providers.mock_provider import MockProvider

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[AdminDep])

MICRO = 1_000_000


class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=100_000)
    monthly_budget_usd: float | None = Field(default=None, gt=0)


class KeyInfo(BaseModel):
    id: int
    name: str
    key_prefix: str
    rate_limit_per_minute: int
    monthly_budget_usd: float | None
    is_active: bool
    created_at: datetime


class KeyCreated(KeyInfo):
    key: str = Field(description="The full API key. It is shown only once.")


def _info(k: ApiKey) -> dict[str, object]:
    return {
        "id": k.id,
        "name": k.name,
        "key_prefix": k.key_prefix,
        "rate_limit_per_minute": k.rate_limit_per_minute,
        "monthly_budget_usd": (
            None if k.monthly_budget_microusd is None else k.monthly_budget_microusd / MICRO
        ),
        "is_active": k.is_active,
        "created_at": k.created_at,
    }


@router.post("/keys", response_model=KeyCreated, status_code=201)
async def create_key(
    body: KeyCreate, session: SessionDep, settings: SettingsDep
) -> dict[str, object]:
    key = generate_key()
    row = ApiKey(
        name=body.name,
        key_prefix=key_display_prefix(key),
        key_hash=hash_key(key),
        rate_limit_per_minute=body.rate_limit_per_minute or settings.default_rate_limit_per_minute,
        monthly_budget_microusd=(
            None if body.monthly_budget_usd is None else round(body.monthly_budget_usd * MICRO)
        ),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return {**_info(row), "key": key}


@router.get("/keys", response_model=list[KeyInfo])
async def list_keys(session: SessionDep) -> list[dict[str, object]]:
    rows = (await session.scalars(select(ApiKey).order_by(ApiKey.id))).all()
    return [_info(k) for k in rows]


@router.delete("/keys/{key_id}", status_code=204)
async def revoke_key(key_id: int, session: SessionDep) -> Response:
    row = await session.get(ApiKey, key_id)
    if row is None:
        raise GatewayError(404, "API key not found.", "invalid_request_error", "key_not_found")
    row.is_active = False
    await session.commit()
    return Response(status_code=204)


@router.get("/usage")
async def all_usage(session: SessionDep) -> dict[str, object]:
    """Usage of every key since the start of the current month (UTC)."""
    since = month_start()
    names = {k.id: k for k in (await session.scalars(select(ApiKey))).all()}
    totals = await usage_totals(session, since)
    return {
        "period_start": since,
        "generated_at": datetime.now(UTC),
        "keys": [
            {
                "api_key_id": t.api_key_id,
                "name": names[t.api_key_id].name if t.api_key_id in names else None,
                "requests": t.requests,
                "cached_requests": t.cached_requests,
                "errors": t.errors,
                "total_tokens": t.total_tokens,
                "cost_usd": t.cost_microusd / MICRO,
            }
            for t in totals
        ],
    }


class MockTuning(BaseModel):
    failure_rate: float | None = Field(default=None, ge=0, le=1)
    latency_ms: int | None = Field(default=None, ge=0, le=60_000)


def _find_mock(gateway_router, name: str) -> MockProvider:
    for provider in gateway_router.providers:
        if isinstance(provider, MockProvider) and provider.name in (name, f"mock-{name}"):
            return provider
    raise GatewayError(
        404, f"No mock provider named {name!r}.", "invalid_request_error", "mock_not_found"
    )


def _mock_info(p: MockProvider) -> dict[str, object]:
    return {"name": p.name, "failure_rate": p.failure_rate, "latency_ms": p.latency_ms}


@router.get("/mock-providers")
async def list_mock_providers(gateway_router: RouterDep) -> list[dict[str, object]]:
    """Mock providers and their current failure rate and latency (mock mode only)."""
    return [_mock_info(p) for p in gateway_router.providers if isinstance(p, MockProvider)]


@router.put("/mock-providers/{name}")
async def tune_mock_provider(
    name: str, body: MockTuning, gateway_router: RouterDep
) -> dict[str, object]:
    """Break or heal a mock provider at runtime. This drives the outage demo."""
    provider = _find_mock(gateway_router, name)
    if body.failure_rate is not None:
        provider.failure_rate = body.failure_rate
    if body.latency_ms is not None:
        provider.latency_ms = body.latency_ms
    return _mock_info(provider)
