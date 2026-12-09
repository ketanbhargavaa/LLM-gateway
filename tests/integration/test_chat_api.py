import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

BODY = {"model": "auto", "messages": [{"role": "user", "content": "hello"}]}


@pytest.fixture
def client():
    settings = Settings(
        provider_mode="mock",
        mock_latency_ms=0,
        breaker_failure_threshold=2,
        breaker_cooldown_seconds=60,
        _env_file=None,
    )
    with TestClient(create_app(settings)) as c:
        yield c


def mocks(client):
    return client.app.state.router.providers


def test_returns_openai_shaped_response(client):
    r = client.post("/v1/chat/completions", json=BODY)
    assert r.status_code == 200
    data = r.json()
    assert data["object"] == "chat.completion"
    assert data["choices"][0]["message"]["content"].endswith("You said: hello")
    assert r.headers["x-gateway-provider"] == "mock-openai"
    assert r.headers["x-gateway-attempts"] == "1"


def test_falls_back_when_primary_is_down(client):
    mocks(client)[0].set_down()
    r = client.post("/v1/chat/completions", json=BODY)
    assert r.status_code == 200
    assert r.headers["x-gateway-provider"] == "mock-gemini"
    assert r.headers["x-gateway-attempts"] == "2"


def test_two_providers_down_still_served_by_third(client):
    mocks(client)[0].set_down()
    mocks(client)[1].set_down()
    r = client.post("/v1/chat/completions", json=BODY)
    assert r.status_code == 200
    assert r.headers["x-gateway-provider"] == "mock-grok"


def test_all_providers_down_returns_502_in_openai_error_format(client):
    for p in mocks(client):
        p.set_down()
    r = client.post("/v1/chat/completions", json=BODY)
    assert r.status_code == 502
    error = r.json()["error"]
    assert error["code"] == "all_providers_failed"
    assert [a["provider"] for a in error["attempts"]] == [
        "mock-openai",
        "mock-gemini",
        "mock-grok",
    ]


def test_returns_503_when_every_breaker_is_open(client):
    for p in mocks(client):
        p.set_down()
    for _ in range(2):  # threshold is 2, so both calls trip every breaker
        client.post("/v1/chat/completions", json=BODY)
    r = client.post("/v1/chat/completions", json=BODY)
    assert r.status_code == 503


def test_provider_status_shows_breaker_opening(client):
    mocks(client)[0].set_down()
    for _ in range(2):
        client.post("/v1/chat/completions", json=BODY)
    status = {p["name"]: p for p in client.get("/providers/status").json()}
    assert status["mock-openai"]["state"] == "open"
    assert status["mock-gemini"]["state"] == "closed"


def test_streaming_is_rejected_for_now(client):
    r = client.post("/v1/chat/completions", json={**BODY, "stream": True})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "stream_not_supported"


def test_empty_messages_rejected(client):
    r = client.post("/v1/chat/completions", json={"model": "auto", "messages": []})
    assert r.status_code == 422


def test_unknown_extra_fields_are_ignored(client):
    r = client.post("/v1/chat/completions", json={**BODY, "top_p": 0.9, "user": "u1"})
    assert r.status_code == 200
