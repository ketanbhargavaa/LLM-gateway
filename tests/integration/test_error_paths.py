"""Failure paths that the happy-path tests never reach."""

import json
import logging

from fastapi.testclient import TestClient

from app.core.cache import ResponseCache
from app.core.circuit_breaker import CircuitBreaker
from app.core.router import Router
from app.main import create_app
from app.observability.logging import configure_logging, request_id_var
from app.providers.base import Provider, ProviderError
from app.providers.mock_provider import MockProvider
from app.schemas import ChatCompletionRequest
from tests.conftest import ADMIN, BODY, auth, make_settings, new_key
from tests.integration.test_observability import value


class RejectingProvider(Provider):
    """Behaves like an upstream that says the request itself is invalid."""

    def __init__(self, name="strict", status=400):
        self.name = name
        self.status = status

    async def complete(self, request):
        raise ProviderError(
            f"{self.name}: upstream returned HTTP {self.status}",
            provider=self.name,
            retryable=False,
            status_code=self.status,
        )


class ExplodingProvider(Provider):
    name = "exploding"

    async def complete(self, request):
        raise RuntimeError("something nobody planned for")


def use_providers(client, *providers):
    client.app.state.router = Router(
        list(providers), breaker_factory=lambda: CircuitBreaker(2, 60), timeout_seconds=5
    )


def chat(client, headers, body=BODY):
    return client.post("/v1/chat/completions", json=body, headers=headers)


def test_provider_rejecting_the_request_returns_400_without_fallback(client, headers):
    spare = MockProvider("spare")
    use_providers(client, RejectingProvider(), spare)

    r = chat(client, headers)

    assert r.status_code == 400
    assert r.json()["error"]["code"] == "rejected_by_provider"
    assert spare.calls == 0  # another provider would reject it too, so nobody else is asked
    assert (
        value(client, "gateway_chat_requests_total", result="bad_request", provider="strict") == 1
    )
    # a bad request is the client's fault: it must not count against the provider's breaker
    assert client.app.state.router.breakers["strict"].consecutive_failures == 0


def test_rejected_request_is_recorded_as_an_error_in_usage(client, headers):
    use_providers(client, RejectingProvider())
    chat(client, headers)
    usage = client.get("/v1/usage", headers=headers).json()
    assert usage["requests"] == 1
    assert usage["errors"] == 1
    assert usage["cost_usd"] == 0


def test_payload_too_large_from_the_provider_maps_to_413(client, headers):
    use_providers(client, RejectingProvider(status=413))
    assert chat(client, headers).status_code == 413


def test_an_unexpected_provider_crash_falls_back_instead_of_failing(client, headers):
    use_providers(client, ExplodingProvider(), MockProvider("backup"))
    r = chat(client, headers)
    assert r.status_code == 200
    assert r.headers["x-gateway-provider"] == "backup"
    assert client.app.state.router.breakers["exploding"].consecutive_failures == 1


def test_a_corrupt_cache_entry_is_treated_as_a_miss(client):
    created = new_key(client)
    h = auth(created)
    body = {**BODY, "temperature": 0}
    assert chat(client, h, body).headers["x-gateway-cache"] == "MISS"

    cache_key = ResponseCache.key_for(created["id"], ChatCompletionRequest.model_validate(body))
    client.portal.call(client.app.state.store.set, cache_key, "{this is not json", 60)

    r = chat(client, h, body)
    assert r.status_code == 200
    assert r.headers["x-gateway-cache"] == "MISS"  # recomputed, not an error


def test_an_unreachable_redis_does_not_take_the_gateway_down():
    # Nothing listens on port 1: this is a real connection failure, not a fake.
    settings = make_settings(redis_url="redis://127.0.0.1:1/0")
    with TestClient(create_app(settings)) as c:
        h = auth(new_key(c))
        r = chat(c, h, {**BODY, "temperature": 0})
        assert r.status_code == 200  # rate limiting and cache failed open
        assert "x-ratelimit-limit" not in r.headers
        assert c.get("/health").status_code == 200
        # failing open must never be silent
        assert value(c, "gateway_dependency_errors_total", dependency="rate_limiter") == 1
        assert value(c, "gateway_dependency_errors_total", dependency="cache_read") == 1


def test_text_log_format_includes_the_request_id(capsys):
    token = request_id_var.set("trace-xyz-12345")
    try:
        configure_logging("INFO", "text")
        logging.getLogger("gateway.test").info("hello text")
    finally:
        request_id_var.reset(token)
        root = logging.getLogger()
        for h in list(root.handlers):
            if getattr(h, "_llm_gateway_handler", False):
                root.removeHandler(h)
        root.setLevel(logging.WARNING)
    out = capsys.readouterr().out
    assert "hello text" in out
    assert "trace-xyz-12345" in out
    assert not out.lstrip().startswith("{")  # readable text, not JSON


def test_admin_key_required_for_mock_controls_even_with_a_valid_client_key(client, key):
    r = client.put("/admin/mock-providers/openai", json={"failure_rate": 1}, headers=auth(key))
    assert r.status_code == 401
    assert json.loads(r.text)["error"]["code"] == "invalid_admin_key"
    assert client.get("/admin/mock-providers", headers=ADMIN).status_code == 200
