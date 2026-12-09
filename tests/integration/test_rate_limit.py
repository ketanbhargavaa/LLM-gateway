from tests.conftest import BODY, auth, new_key


def chat(client, headers):
    return client.post("/v1/chat/completions", json=BODY, headers=headers)


def freeze_clock(client, now=1_000_000.0):
    client.app.state.clock = lambda: now


def test_limit_is_enforced_with_headers(client):
    freeze_clock(client)
    h = auth(new_key(client, rate_limit_per_minute=2))

    first = chat(client, h)
    assert first.status_code == 200
    assert first.headers["x-ratelimit-limit"] == "2"
    assert first.headers["x-ratelimit-remaining"] == "1"
    assert chat(client, h).headers["x-ratelimit-remaining"] == "0"

    blocked = chat(client, h)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limit_exceeded"
    assert int(blocked.headers["retry-after"]) >= 1


def test_limit_resets_in_the_next_minute(client):
    freeze_clock(client, 1_000_000.0)
    h = auth(new_key(client, rate_limit_per_minute=1))
    assert chat(client, h).status_code == 200
    assert chat(client, h).status_code == 429
    freeze_clock(client, 1_000_000.0 + 61)
    assert chat(client, h).status_code == 200


def test_limits_are_per_key(client):
    freeze_clock(client)
    a = auth(new_key(client, name="a", rate_limit_per_minute=1))
    b = auth(new_key(client, name="b", rate_limit_per_minute=1))
    assert chat(client, a).status_code == 200
    assert chat(client, a).status_code == 429
    assert chat(client, b).status_code == 200


def test_default_limit_comes_from_settings(client):
    created = new_key(client)
    assert created["rate_limit_per_minute"] == 60


class BrokenStore:
    async def incr(self, *a, **k):
        raise ConnectionError("redis down")

    get = set = ttl = incr

    async def aclose(self):
        pass


def test_requests_still_served_when_the_store_is_down(client, headers):
    client.app.state.store = BrokenStore()
    r = client.post("/v1/chat/completions", json={**BODY, "temperature": 0}, headers=headers)
    assert r.status_code == 200
    assert "x-ratelimit-limit" not in r.headers
