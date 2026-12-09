from tests.conftest import ADMIN, BODY, auth, new_key

DETERMINISTIC = {**BODY, "temperature": 0}


def chat(client, headers, body=BODY):
    return client.post("/v1/chat/completions", json=body, headers=headers)


def usage(client, headers):
    return client.get("/v1/usage", headers=headers).json()


def test_usage_requires_a_key(client):
    assert client.get("/v1/usage").status_code == 401


def test_usage_starts_at_zero(client, headers):
    u = usage(client, headers)
    assert u["requests"] == 0
    assert u["cost_usd"] == 0
    assert u["monthly_budget_usd"] is None
    assert u["by_provider"] == []


def test_usage_counts_tokens_and_cost(client, headers):
    # mock provider: prompt "hello" = 1 token, reply "[mock-openai] You said: hello" = 4 tokens
    # mock price: $1 / $2 per million tokens -> 1*1 + 4*2 = 9 micro-dollars per request
    chat(client, headers)
    chat(client, headers)
    u = usage(client, headers)
    assert u["requests"] == 2
    assert u["prompt_tokens"] == 2
    assert u["completion_tokens"] == 8
    assert u["total_tokens"] == 10
    assert u["cost_usd"] == 18 / 1_000_000
    assert u["by_provider"][0]["provider"] == "mock-openai"
    assert u["by_provider"][0]["requests"] == 2


def test_cache_hits_are_logged_but_cost_nothing(client, headers):
    chat(client, headers, DETERMINISTIC)
    chat(client, headers, DETERMINISTIC)
    u = usage(client, headers)
    assert u["requests"] == 2
    assert u["cached_requests"] == 1
    assert u["cost_usd"] == 9 / 1_000_000


def test_failed_requests_are_logged_as_errors(client, headers):
    from tests.conftest import mocks

    for p in mocks(client):
        p.set_down()
    chat(client, headers)
    u = usage(client, headers)
    assert u["requests"] == 1
    assert u["errors"] == 1
    assert u["cost_usd"] == 0


def test_usage_is_separate_per_key(client):
    a, b = auth(new_key(client, name="a")), auth(new_key(client, name="b"))
    chat(client, a)
    assert usage(client, a)["requests"] == 1
    assert usage(client, b)["requests"] == 0


def test_budget_blocks_requests_after_it_is_spent(client):
    # 5 micro-dollar budget; one request costs 9, so the second request is refused
    h = auth(new_key(client, monthly_budget_usd=0.000005))
    assert chat(client, h).status_code == 200
    blocked = chat(client, h)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "budget_exceeded"
    u = usage(client, h)
    assert u["budget_remaining_usd"] == 0
    assert u["requests"] == 1  # the blocked request is not logged as usage


def test_budget_does_not_affect_other_keys(client):
    limited = auth(new_key(client, name="limited", monthly_budget_usd=0.000005))
    free = auth(new_key(client, name="free"))
    chat(client, limited)
    assert chat(client, limited).status_code == 429
    assert chat(client, free).status_code == 200


def test_admin_usage_lists_every_key(client):
    a = auth(new_key(client, name="alpha"))
    b = auth(new_key(client, name="beta"))
    chat(client, a)
    chat(client, a)
    chat(client, b)
    report = client.get("/admin/usage", headers=ADMIN).json()
    by_name = {k["name"]: k for k in report["keys"]}
    assert by_name["alpha"]["requests"] == 2
    assert by_name["beta"]["requests"] == 1
    assert by_name["alpha"]["cost_usd"] == 18 / 1_000_000
