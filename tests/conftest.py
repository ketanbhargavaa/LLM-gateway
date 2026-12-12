import asyncio
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]

# Optional: run the whole suite against real services instead of SQLite and the in-memory store.
#   TEST_DATABASE_URL=postgresql+asyncpg://gateway:gateway@localhost:55432/gateway_test
#   TEST_REDIS_URL=redis://localhost:56379/15
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or None
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL") or None
ADMIN_KEY = "admin-test-secret"
ADMIN = {"Authorization": f"Bearer {ADMIN_KEY}"}
BODY = {"model": "auto", "messages": [{"role": "user", "content": "hello"}]}


def make_settings(**overrides) -> Settings:
    values = {
        "provider_mode": "mock",
        "mock_latency_ms": 0,
        "breaker_failure_threshold": 2,
        "breaker_cooldown_seconds": 60,
        "database_url": TEST_DATABASE_URL or "sqlite+aiosqlite:///:memory:",
        "redis_url": TEST_REDIS_URL,
        "create_tables_on_startup": True,
        "admin_api_key": ADMIN_KEY,
        "pricing_file": str(ROOT / "pricing.json"),
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def client():
    with TestClient(create_app(make_settings())) as c:
        yield c


def new_key(client: TestClient, **body) -> dict:
    """Create an API key through the admin API. The result includes the plaintext key."""
    r = client.post("/admin/keys", json={"name": "test", **body}, headers=ADMIN)
    assert r.status_code == 201, r.text
    return r.json()


def auth(key: dict) -> dict:
    return {"Authorization": f"Bearer {key['key']}"}


@pytest.fixture
def key(client):
    return new_key(client)


@pytest.fixture
def headers(key):
    return auth(key)


def mocks(client):
    return client.app.state.router.providers


def _reset_real_database(url: str) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db.models import Base

    async def run() -> None:
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(run())


def _flush_real_redis(url: str) -> None:
    import redis

    client = redis.Redis.from_url(url)
    client.flushdb()
    client.close()


@pytest.fixture(autouse=True)
def _clean_real_services():
    """Start every test from empty tables and an empty Redis, when real services are used."""
    if TEST_DATABASE_URL:
        # Safety: this drops every table, so refuse anything not clearly a test database.
        if "test" not in TEST_DATABASE_URL.rsplit("/", 1)[-1]:
            raise RuntimeError(
                "TEST_DATABASE_URL must point at a database whose name contains 'test'"
            )
        _reset_real_database(TEST_DATABASE_URL)
    if TEST_REDIS_URL:
        if not TEST_REDIS_URL.rstrip("/").rsplit("/", 1)[-1].isdigit():
            raise RuntimeError(
                "TEST_REDIS_URL must name a database number, e.g. redis://host:6379/15"
            )
        _flush_real_redis(TEST_REDIS_URL)
    yield
