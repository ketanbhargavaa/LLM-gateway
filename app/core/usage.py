import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import case, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import UsageLog

logger = logging.getLogger("gateway.usage")


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return datetime(now.year, now.month, 1, tzinfo=UTC)


async def record_usage(
    session: AsyncSession,
    *,
    api_key_id: int,
    provider: str | None,
    model: str | None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cost_microusd: int = 0,
    cached: bool = False,
    status: str = "ok",
    latency_ms: int = 0,
) -> None:
    """Write one usage row. A logging failure must never fail the client's request."""
    try:
        session.add(
            UsageLog(
                api_key_id=api_key_id,
                provider=provider,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
                cost_microusd=cost_microusd,
                cached=cached,
                status=status,
                latency_ms=latency_ms,
            )
        )
        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        logger.exception("could not record usage for key %s", api_key_id)


async def month_spend_microusd(session: AsyncSession, api_key_id: int) -> int:
    total = await session.scalar(
        select(func.coalesce(func.sum(UsageLog.cost_microusd), 0)).where(
            UsageLog.api_key_id == api_key_id, UsageLog.created_at >= month_start()
        )
    )
    return int(total or 0)


@dataclass
class UsageTotals:
    api_key_id: int
    requests: int = 0
    cached_requests: int = 0
    errors: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_microusd: int = 0


def _sum(condition_or_column, *, flag: bool = False):
    expr = case((condition_or_column, 1), else_=0) if flag else condition_or_column
    return func.coalesce(func.sum(expr), 0)


async def usage_totals(
    session: AsyncSession, since: datetime, api_key_id: int | None = None
) -> list[UsageTotals]:
    query = (
        select(
            UsageLog.api_key_id,
            func.count(),
            _sum(UsageLog.cached.is_(True), flag=True),
            _sum(UsageLog.status == "error", flag=True),
            _sum(UsageLog.prompt_tokens),
            _sum(UsageLog.completion_tokens),
            _sum(UsageLog.total_tokens),
            _sum(UsageLog.cost_microusd),
        )
        .where(UsageLog.created_at >= since)
        .group_by(UsageLog.api_key_id)
        .order_by(UsageLog.api_key_id)
    )
    if api_key_id is not None:
        query = query.where(UsageLog.api_key_id == api_key_id)
    rows = (await session.execute(query)).all()
    return [UsageTotals(*(int(v) for v in row)) for row in rows]


async def usage_by_provider(
    session: AsyncSession, api_key_id: int, since: datetime
) -> list[dict[str, object]]:
    rows = (
        await session.execute(
            select(
                UsageLog.provider,
                func.count(),
                _sum(UsageLog.total_tokens),
                _sum(UsageLog.cost_microusd),
            )
            .where(
                UsageLog.api_key_id == api_key_id,
                UsageLog.created_at >= since,
                UsageLog.provider.is_not(None),
            )
            .group_by(UsageLog.provider)
            .order_by(UsageLog.provider)
        )
    ).all()
    return [
        {
            "provider": provider,
            "requests": int(count),
            "total_tokens": int(tokens),
            "cost_usd": int(cost) / 1_000_000,
        }
        for provider, count, tokens, cost in rows
    ]
