from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
ADMIN_KEY = "admin-test-secret"
ADMIN = {"Authorization": f"Bearer {ADMIN_KEY}"}
BODY = {"model": "auto", "messages": [{"role": "user", "content": "hello"}]}


def make_settings(**overrides) -> Settings:
    values = {
        "provider_mode": "mock",
        "mock_latency_ms": 0,
        "breaker_failure_threshold": 2,
        "breaker_cooldown_seconds": 60,
        "database_url": "sqlite+aiosqlite:///:memory:",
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
