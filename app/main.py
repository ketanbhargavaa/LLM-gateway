from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.api import chat, health, providers
from app.config import Settings, get_settings
from app.core.factory import build_router
from app.errors import GatewayError, gateway_error_handler


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with httpx.AsyncClient() as client:
        app.state.router = build_router(app.state.settings, client)
        yield


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)
    app.state.settings = settings
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(providers.router)
    app.add_exception_handler(GatewayError, gateway_error_handler)
    return app


app = create_app()
