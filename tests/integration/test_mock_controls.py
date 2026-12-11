from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import ADMIN, BODY, auth, make_settings, new_key


def put(client, name, body):
    return client.put(f"/admin/mock-providers/{name}", json=body, headers=ADMIN)


def test_list_mock_providers(client):
    r = client.get("/admin/mock-providers", headers=ADMIN)
    assert [p["name"] for p in r.json()] == ["mock-openai", "mock-gemini", "mock-grok"]


def test_breaking_a_provider_at_runtime_triggers_fallback_and_healing_restores_it(client, headers):
    assert put(client, "openai", {"failure_rate": 1.0}).json()["failure_rate"] == 1.0
    r = client.post("/v1/chat/completions", json=BODY, headers=headers)
    assert r.headers["x-gateway-provider"] == "mock-gemini"

    put(client, "mock-openai", {"failure_rate": 0})  # the full name works too
    client.app.state.router.breakers["mock-openai"].record_success()
    r = client.post("/v1/chat/completions", json=BODY, headers=headers)
    assert r.headers["x-gateway-provider"] == "mock-openai"


def test_latency_can_be_changed(client):
    assert put(client, "grok", {"latency_ms": 250}).json()["latency_ms"] == 250


def test_unknown_provider_is_404(client):
    assert put(client, "nope", {"failure_rate": 1}).status_code == 404


def test_values_are_validated(client):
    assert put(client, "openai", {"failure_rate": 2}).status_code == 422
    assert put(client, "openai", {"latency_ms": -5}).status_code == 422


def test_requires_the_admin_key(client, key):
    assert client.put("/admin/mock-providers/openai", json={"failure_rate": 1}).status_code == 401
    r = client.put("/admin/mock-providers/openai", json={"failure_rate": 1}, headers=auth(key))
    assert r.status_code == 401


def test_not_available_with_live_providers():
    settings = make_settings(provider_mode="live", openai_api_key="k", openai_model="m")
    with TestClient(create_app(settings)) as live:
        assert live.get("/admin/mock-providers", headers=ADMIN).json() == []
        assert put(live, "openai", {"failure_rate": 1}).status_code == 404
        new_key(live)  # the rest of the API still works
