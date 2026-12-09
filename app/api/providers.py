from fastapi import APIRouter

from app.dependencies import AdminDep, RouterDep

router = APIRouter(tags=["providers"], dependencies=[AdminDep])


@router.get("/providers/status")
async def providers_status(gateway_router: RouterDep) -> list[dict[str, object]]:
    """Circuit-breaker state of every provider, in priority order. Admin only."""
    return [
        {
            "name": p.name,
            "state": gateway_router.breakers[p.name].state.value,
            "consecutive_failures": gateway_router.breakers[p.name].consecutive_failures,
        }
        for p in gateway_router.providers
    ]
