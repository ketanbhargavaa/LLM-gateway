"""Many simultaneous HTTP requests through the whole stack (auth, limits, cache, DB, metrics)."""

import asyncio

import httpx
import pytest
from prometheus_client.parser import text_string_to_metric_families

from app.main import create_app
from tests.conftest import ADMIN, BODY, TEST_DATABASE_URL, make_settings


@pytest.fixture
async def stack(tmp_path):
    # A file-based SQLite database, so concurrent requests use separate connections.
    url = TEST_DATABASE_URL or f"sqlite+aiosqlite:///{tmp_path}/concurrency.db"
    app = create_app(make_settings(database_url=url))
    async with app.router.lifespan_context(app):
        app.state.clock = lambda: 1_000_000.0  # freeze the rate-limit window
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield app, client


async def make_key(client, **body):
    r = await client.post("/admin/keys", json={"name": "load", **body}, headers=ADMIN)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['key']}"}


def metric(text: str, name: str, **labels) -> float:
    total = 0.0
    for family in text_string_to_metric_families(text):
        for s in family.samples:
            if s.name == name and all(s.labels.get(k) == v for k, v in labels.items()):
                total += s.value
    return total


async def test_the_rate_limit_is_exact_under_concurrent_load(stack):
    app, client = stack
    headers = await make_key(client, rate_limit_per_minute=30)

    responses = await asyncio.gather(
        *[client.post("/v1/chat/completions", json=BODY, headers=headers) for _ in range(120)]
    )

    codes = [r.status_code for r in responses]
    assert codes.count(200) == 30
    assert codes.count(429) == 90
    assert set(codes) == {200, 429}  # no 5xx anywhere


async def test_every_request_is_counted_exactly_once_everywhere(stack):
    app, client = stack
    headers = await make_key(client, rate_limit_per_minute=1000)

    responses = await asyncio.gather(
        *[
            client.post(
                "/v1/chat/completions",
                json={"messages": [{"role": "user", "content": f"question {i}"}]},
                headers=headers,
            )
            for i in range(150)
        ]
    )

    assert all(r.status_code == 200 for r in responses)
    usage = (await client.get("/v1/usage", headers=headers)).json()
    assert usage["requests"] == 150  # database: no lost or duplicated rows
    text = (await client.get("/metrics")).text
    assert metric(text, "gateway_chat_requests_total", result="success") == 150  # metrics agree
    assert len({r.headers["x-request-id"] for r in responses}) == 150  # unique request IDs


async def test_a_provider_outage_during_a_burst_never_fails_a_client(stack):
    app, client = stack
    headers = await make_key(client, rate_limit_per_minute=1000)
    app.state.router.providers[0].set_down()

    responses = await asyncio.gather(
        *[
            client.post(
                "/v1/chat/completions",
                json={"messages": [{"role": "user", "content": f"q{i}"}]},
                headers=headers,
            )
            for i in range(100)
        ]
    )

    assert all(r.status_code == 200 for r in responses)
    assert {r.headers["x-gateway-provider"] for r in responses} == {"mock-gemini"}


async def test_budget_checks_stay_consistent_under_concurrency(stack):
    """Characterisation: the budget is checked before the request and spend is recorded after, so
    concurrent requests can overshoot it. What must hold: no server errors, and the database
    matches what was served."""
    app, client = stack
    headers = await make_key(client, rate_limit_per_minute=1000, monthly_budget_usd=0.000009)

    responses = await asyncio.gather(
        *[
            client.post(
                "/v1/chat/completions",
                json={"messages": [{"role": "user", "content": f"hello {i}"}]},
                headers=headers,
            )
            for i in range(20)
        ]
    )

    codes = [r.status_code for r in responses]
    assert set(codes) <= {200, 429}
    served = codes.count(200)
    assert served >= 1
    usage = (await client.get("/v1/usage", headers=headers)).json()
    assert usage["requests"] == served
    # later requests are refused once the spend is visible
    after = await client.post("/v1/chat/completions", json=BODY, headers=headers)
    assert after.status_code == 429
