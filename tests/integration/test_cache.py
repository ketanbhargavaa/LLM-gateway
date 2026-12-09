from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import BODY, auth, make_settings, mocks, new_key

DETERMINISTIC = {**BODY, "temperature": 0}


def chat(client, headers, body=DETERMINISTIC):
    return client.post("/v1/chat/completions", json=body, headers=headers)


def test_second_identical_request_is_served_from_cache(client, headers):
    first = chat(client, headers)
    second = chat(client, headers)
    assert first.headers["x-gateway-cache"] == "MISS"
    assert second.headers["x-gateway-cache"] == "HIT"
    assert second.json() == first.json()
    assert sum(p.calls for p in mocks(client)) == 1  # the provider was only called once


def test_different_prompt_is_a_miss(client, headers):
    chat(client, headers)
    other = {"temperature": 0, "messages": [{"role": "user", "content": "something else"}]}
    assert chat(client, headers, other).headers["x-gateway-cache"] == "MISS"


def test_requests_without_temperature_zero_bypass_the_cache_by_default(client, headers):
    assert chat(client, headers, BODY).headers["x-gateway-cache"] == "BYPASS"
    assert chat(client, headers, BODY).headers["x-gateway-cache"] == "BYPASS"
    assert sum(p.calls for p in mocks(client)) == 2


def test_cache_is_not_shared_between_keys(client):
    a, b = auth(new_key(client, name="a")), auth(new_key(client, name="b"))
    chat(client, a)
    assert chat(client, b).headers["x-gateway-cache"] == "MISS"
    assert chat(client, a).headers["x-gateway-cache"] == "HIT"


def test_cache_all_mode_caches_every_request():
    with TestClient(create_app(make_settings(cache_mode="all"))) as c:
        h = auth(new_key(c))
        assert (
            c.post("/v1/chat/completions", json=BODY, headers=h).headers["x-gateway-cache"]
            == "MISS"
        )
        assert (
            c.post("/v1/chat/completions", json=BODY, headers=h).headers["x-gateway-cache"] == "HIT"
        )


def test_cache_can_be_disabled():
    with TestClient(create_app(make_settings(cache_enabled=False))) as c:
        h = auth(new_key(c))
        r = c.post("/v1/chat/completions", json=DETERMINISTIC, headers=h)
        assert r.headers["x-gateway-cache"] == "BYPASS"


def test_cache_hit_still_works_when_every_provider_is_down(client, headers):
    chat(client, headers)
    for p in mocks(client):
        p.set_down()
    r = chat(client, headers)
    assert r.status_code == 200
    assert r.headers["x-gateway-cache"] == "HIT"


def test_failed_requests_are_not_cached(client, headers):
    for p in mocks(client):
        p.set_down()
    assert chat(client, headers).status_code == 502
    for p in mocks(client):
        p.set_down(False)
    r = chat(client, headers)
    assert r.status_code == 200
    assert r.headers["x-gateway-cache"] == "MISS"
