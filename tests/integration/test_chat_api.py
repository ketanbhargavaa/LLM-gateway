from tests.conftest import BODY, mocks


def post(client, headers, body=BODY):
    return client.post("/v1/chat/completions", json=body, headers=headers)


def test_returns_openai_shaped_response(client, headers):
    r = post(client, headers)
    assert r.status_code == 200
    data = r.json()
    assert data["object"] == "chat.completion"
    assert data["choices"][0]["message"]["content"].endswith("You said: hello")
    assert r.headers["x-gateway-provider"] == "mock-openai"
    assert r.headers["x-gateway-attempts"] == "1"


def test_falls_back_when_primary_is_down(client, headers):
    mocks(client)[0].set_down()
    r = post(client, headers)
    assert r.status_code == 200
    assert r.headers["x-gateway-provider"] == "mock-gemini"
    assert r.headers["x-gateway-attempts"] == "2"


def test_two_providers_down_still_served_by_third(client, headers):
    mocks(client)[0].set_down()
    mocks(client)[1].set_down()
    assert post(client, headers).headers["x-gateway-provider"] == "mock-grok"


def test_all_providers_down_returns_502_in_openai_error_format(client, headers):
    for p in mocks(client):
        p.set_down()
    r = post(client, headers)
    assert r.status_code == 502
    error = r.json()["error"]
    assert error["code"] == "all_providers_failed"
    assert [a["provider"] for a in error["attempts"]] == [
        "mock-openai",
        "mock-gemini",
        "mock-grok",
    ]


def test_returns_503_when_every_breaker_is_open(client, headers):
    for p in mocks(client):
        p.set_down()
    for _ in range(2):  # threshold is 2, so both calls trip every breaker
        post(client, headers)
    assert post(client, headers).status_code == 503


def test_provider_status_shows_breaker_opening(client, headers):
    from tests.conftest import ADMIN

    mocks(client)[0].set_down()
    for _ in range(2):
        post(client, headers)
    status = {p["name"]: p for p in client.get("/providers/status", headers=ADMIN).json()}
    assert status["mock-openai"]["state"] == "open"
    assert status["mock-gemini"]["state"] == "closed"


def test_streaming_is_rejected_for_now(client, headers):
    r = post(client, headers, {**BODY, "stream": True})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "stream_not_supported"


def test_empty_messages_rejected(client, headers):
    assert post(client, headers, {"model": "auto", "messages": []}).status_code == 422


def test_extra_fields_are_accepted(client, headers):
    assert post(client, headers, {**BODY, "top_p": 0.9, "user": "u1"}).status_code == 200


def test_developer_role_and_list_content_are_accepted(client, headers):
    body = {
        "messages": [
            {"role": "developer", "content": "be brief"},
            {"role": "user", "content": [{"type": "text", "text": "hello parts"}]},
        ]
    }
    r = post(client, headers, body)
    assert r.status_code == 200
    assert r.json()["choices"][0]["message"]["content"].endswith("You said: hello parts")


def test_health_needs_no_key(client):
    assert client.get("/health").status_code == 200
