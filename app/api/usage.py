from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.usage import UsageTotals, month_start, usage_by_provider, usage_totals
from app.dependencies import ApiKeyDep, SessionDep

router = APIRouter(prefix="/v1", tags=["usage"])

MICRO = 1_000_000


class ProviderUsage(BaseModel):
    provider: str
    requests: int
    total_tokens: int
    cost_usd: float


class UsageReport(BaseModel):
    period_start: datetime
    requests: int
    cached_requests: int
    errors: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    monthly_budget_usd: float | None
    budget_remaining_usd: float | None
    by_provider: list[ProviderUsage]


@router.get("/usage", response_model=UsageReport)
async def my_usage(api_key: ApiKeyDep, session: SessionDep) -> dict[str, object]:
    """Your own usage and spend since the start of the current month (UTC)."""
    since = month_start()
    rows = await usage_totals(session, since, api_key_id=api_key.id)
    totals = rows[0] if rows else UsageTotals(api_key_id=api_key.id)
    budget = api_key.monthly_budget_microusd
    return {
        "period_start": since,
        "requests": totals.requests,
        "cached_requests": totals.cached_requests,
        "errors": totals.errors,
        "prompt_tokens": totals.prompt_tokens,
        "completion_tokens": totals.completion_tokens,
        "total_tokens": totals.total_tokens,
        "cost_usd": totals.cost_microusd / MICRO,
        "monthly_budget_usd": None if budget is None else budget / MICRO,
        "budget_remaining_usd": (
            None if budget is None else max(0, budget - totals.cost_microusd) / MICRO
        ),
        "by_provider": await usage_by_provider(session, api_key.id, since),
    }
