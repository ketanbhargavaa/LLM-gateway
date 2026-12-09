import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.api import admin, chat, health, providers, usage
from app.config import Settings, get_settings
from app.core.factory import build_router
from app.core.pricing import Pricing
from app.core.store import MemoryStore, RedisStore
from app.db.models import Base
from app.db.session import create_engine, create_session_factory
from app.errors import GatewayError, gateway_error_handler

logger = logging.getLogger("gateway")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    engine = create_engine(settings.database_url)
    if settings.create_tables_on_startup:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)

    if settings.redis_url:
        app.state.store = RedisStore.from_url(settings.redis_url)
        logger.info("using Redis for rate limits and cache")
    else:
        app.state.store = MemoryStore()
        logger.warning("REDIS_URL not set: using an in-memory store (single process only)")
    app.state.clock = time.time
    app.state.pricing = Pricing.load(settings.pricing_file)

    async with httpx.AsyncClient() as client:
        app.state.router = build_router(settings, client)
        try:
            yield
        finally:
            await app.state.store.aclose()
            await engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title=settings.app_name, version="0.3.0", lifespan=lifespan)
    app.state.settings = settings
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(usage.router)
    app.include_router(admin.router)
    app.include_router(providers.router)
    app.add_exception_handler(GatewayError, gateway_error_handler)
    return app


app = create_app()
