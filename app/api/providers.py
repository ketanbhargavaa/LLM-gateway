from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.router import Router
from app.dependencies import get_router

router = APIRouter(tags=["providers"])


@router.get("/providers/status")
async def providers_status(
    gateway_router: Annotated[Router, Depends(get_router)],
) -> list[dict[str, object]]:
    """Circuit-breaker state of every provider, in priority order."""
    return [
        {
            "name": p.name,
            "state": gateway_router.breakers[p.name].state.value,
            "consecutive_failures": gateway_router.breakers[p.name].consecutive_failures,
        }
        for p in gateway_router.providers
    ]
