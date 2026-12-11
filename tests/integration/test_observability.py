import json
import logging

from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families

from app.main import create_app
from app.observability.logging import JsonFormatter
from tests.conftest import BODY, auth, make_settings, mocks, new_key

DETERMINISTIC = {**BODY, "temperature": 0}


def chat(client, headers, body=BODY, request_id=None):
    sent = {**headers, **({"X-Request-ID": request_id} if request_id else {})}
    return client.post("/v1/chat/completions", json=body, headers=sent)


def scrape(client) -> str:
    r = client.get("/metrics")
    assert r.status_code == 200
    return r.text


def value(client, name: str, **labels) -> float | None:
    """Sum of all samples called `name` whose labels include `labels`; None if there is none."""
    found = None
    for family in text_string_to_metric_families(scrape(client)):
        for s in family.samples:
            if s.name == name and all(s.labels.get(k) == v for k, v in labels.items()):
                found = (found or 0) + s.value
    return found


# ---------------- /metrics ----------------
def test_metrics_endpoint_serves_prometheus_text(client):
    r = client.get("/metrics")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert "gateway_info" in r.text


def test_metrics_endpoint_is_hidden_from_the_api_docs(client):
    assert "/metrics" not in client.get("/openapi.json").json()["paths"]


def test_http_requests_use_the_route_template(client, headers):
    chat(client, headers)
    assert (
        value(
            client,
            "gateway_http_requests_total",
            method="POST",
            route="/v1/chat/completions",
            status="200",
        )
        == 1
    )


def test_unknown_paths_share_one_label_so_scanners_cannot_blow_up_cardinality(client):
    for path in ("/nope1", "/nope2", "/wp-admin"):
        client.get(path)
    assert value(client, "gateway_http_requests_total", route="unmatched", status="404") == 3


def test_scrapes_are_not_counted_in_http_metrics(client):
    scrape(client)
    scrape(client)
    assert value(client, "gateway_http_requests_total", route="/metrics") is None


def test_success_is_counted_with_provider_and_latency(client, headers):
    chat(client, headers)
    assert (
        value(client, "gateway_chat_requests_total", result="success", provider="mock-openai") == 1
    )
    assert (
        value(
            client,
            "gateway_chat_request_duration_seconds_count",
            result="success",
            provider="mock-openai",
        )
        == 1
    )


def test_tokens_and_cost_are_counted(client, headers):
    # "hello" = 1 prompt token, reply = 4 tokens, mock price $1/$2 per million -> 9 micro-USD
    chat(client, headers)
    assert value(client, "gateway_tokens_total", provider="mock-openai", type="prompt") == 1
    assert value(client, "gateway_tokens_total", provider="mock-openai", type="completion") == 4
    assert abs(value(client, "gateway_cost_usd_total", provider="mock-openai") - 9e-6) < 1e-12


def test_fallback_is_visible_in_metrics(client, headers):
    mocks(client)[0].set_down()
    chat(client, headers)
    assert (
        value(client, "gateway_provider_attempts_total", provider="mock-openai", outcome="failed")
        == 1
    )
    assert (
        value(client, "gateway_provider_attempts_total", provider="mock-gemini", outcome="success")
        == 1
    )
    assert value(client, "gateway_fallbacks_total", to_provider="mock-gemini") == 1


def test_no_fallback_is_counted_when_the_primary_answers(client, headers):
    chat(client, headers)
    assert value(client, "gateway_fallbacks_total") is None


def test_circuit_breaker_gauge_follows_the_breaker(client, headers):
    assert value(client, "gateway_circuit_breaker_state", provider="mock-openai") == 0
    mocks(client)[0].set_down()
    for _ in range(2):  # the test breaker opens after 2 failures
        chat(client, headers)
    assert value(client, "gateway_circuit_breaker_state", provider="mock-openai") == 2
    assert value(client, "gateway_circuit_breaker_state", provider="mock-gemini") == 0
    assert (
        value(
            client,
            "gateway_provider_attempts_total",
            provider="mock-openai",
            outcome="skipped_circuit_open",
        )
        is None
    )
    chat(client, headers)
    assert (
        value(
            client,
            "gateway_provider_attempts_total",
            provider="mock-openai",
            outcome="skipped_circuit_open",
        )
        == 1
    )


def test_total_outage_is_counted(client, headers):
    for p in mocks(client):
        p.set_down()
    assert chat(client, headers).status_code == 502
    assert (
        value(client, "gateway_chat_requests_total", result="all_providers_failed", provider="none")
        == 1
    )
    assert (
        value(
            client,
            "gateway_http_requests_total",
            route="/v1/chat/completions",
            status="502",
        )
        == 1
    )


def test_cache_hits_are_counted_and_cost_no_tokens(client, headers):
    chat(client, headers, DETERMINISTIC)
    chat(client, headers, DETERMINISTIC)
    assert value(client, "gateway_chat_requests_total", result="cache_hit", provider="cache") == 1
    # the cache hit must not be credited to the provider that wrote the original answer
    assert (
        value(client, "gateway_chat_requests_total", result="success", provider="mock-openai") == 1
    )
    assert value(client, "gateway_chat_requests_total", result="success") == 1
    assert value(client, "gateway_tokens_total", provider="mock-openai", type="prompt") == 1


def test_rejections_are_counted(client):
    client.app.state.clock = lambda: 1_000_000.0
    limited = auth(new_key(client, name="limited", rate_limit_per_minute=1))
    chat(client, limited)
    assert chat(client, limited).status_code == 429
    assert value(client, "gateway_rejections_total", reason="rate_limit") == 1

    poor = auth(new_key(client, name="poor", monthly_budget_usd=0.000005))
    chat(client, poor)
    assert chat(client, poor).status_code == 429
    assert value(client, "gateway_rejections_total", reason="budget_exceeded") == 1


def test_metrics_never_contain_api_keys_or_a_per_key_label(client):
    created = new_key(client)
    chat(client, auth(created))
    text = scrape(client)
    assert created["key"] not in text
    assert "api_key" not in text


def test_each_app_has_its_own_registry(headers, client):
    chat(client, headers)
    with TestClient(create_app(make_settings())) as other:
        assert value(other, "gateway_chat_requests_total", result="success") is None


# ---------------- request IDs ----------------
def test_request_id_is_generated(client, headers):
    r = chat(client, headers)
    assert len(r.headers["x-request-id"]) == 32


def test_valid_request_id_is_echoed(client, headers):
    r = chat(client, headers, request_id="trace-abc-12345")
    assert r.headers["x-request-id"] == "trace-abc-12345"


def test_unsafe_request_id_is_replaced(client, headers):
    for bad in ("short", "has spaces in it!!", "x" * 200, '{"a":1}\tinjected'):
        r = client.get("/health", headers={"X-Request-ID": bad})
        assert r.headers["x-request-id"] != bad
        assert len(r.headers["x-request-id"]) == 32


def test_request_id_is_present_on_error_responses(client):
    r = client.post("/v1/chat/completions", json=BODY)  # no API key -> 401
    assert r.status_code == 401
    assert len(r.headers["x-request-id"]) == 32


# ---------------- structured logs ----------------
class _Collect(logging.Handler):
    def __init__(self):
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.lines: list[str] = []

    def emit(self, record):
        self.lines.append(self.format(record))


def _capture():
    handler = _Collect()
    logging.getLogger().addHandler(handler)
    return handler


def test_logs_are_json_with_request_id_and_never_contain_the_prompt(client, headers):
    handler = _capture()
    try:
        secret_prompt = {"messages": [{"role": "user", "content": "my-secret-prompt-text"}]}
        chat(client, headers, secret_prompt, request_id="trace-abc-12345")
    finally:
        logging.getLogger().removeHandler(handler)

    records = [json.loads(line) for line in handler.lines]  # every line must be valid JSON
    access = next(r for r in records if r["message"] == "request")
    assert access["request_id"] == "trace-abc-12345"
    assert access["status"] == 200
    assert access["path"] == "/v1/chat/completions"
    assert access["method"] == "POST"

    done = next(r for r in records if r["message"] == "chat completed")
    assert done["request_id"] == "trace-abc-12345"
    assert done["provider"] == "mock-openai"
    assert done["result"] == "success"
    assert done["fell_back"] is False

    assert "my-secret-prompt-text" not in "\n".join(handler.lines)
    assert "You said" not in "\n".join(handler.lines)  # the reply is not logged either


def test_failures_and_fallbacks_are_logged(client, headers):
    mocks(client)[0].set_down()
    handler = _capture()
    try:
        chat(client, headers)
    finally:
        logging.getLogger().removeHandler(handler)
    records = [json.loads(line) for line in handler.lines]
    assert any(r["level"] == "WARNING" and "mock-openai" in r["message"] for r in records)
    assert next(r for r in records if r["message"] == "chat completed")["fell_back"] is True


def test_health_and_metrics_polling_is_not_logged(client):
    handler = _capture()
    try:
        client.get("/health")
        client.get("/metrics")
    finally:
        logging.getLogger().removeHandler(handler)
    assert [line for line in handler.lines if '"message": "request"' in line] == []


def test_the_query_string_is_not_logged(client):
    handler = _capture()
    try:
        client.get("/nope?token=supersecret")
    finally:
        logging.getLogger().removeHandler(handler)
    assert "supersecret" not in "\n".join(handler.lines)
