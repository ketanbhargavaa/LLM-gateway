import json

import httpx
import pytest

from app.providers.base import ProviderError
from app.providers.openai_compat import OpenAICompatibleProvider
from app.schemas import ChatCompletionRequest, ChatMessage

REQUEST = ChatCompletionRequest(
    model="auto", messages=[ChatMessage(role="user", content="hi")], max_tokens=20
)
OK_BODY = {
    "id": "x1",
    "object": "chat.completion",
    "created": 1,
    "model": "upstream-model",
    "choices": [{"index": 0, "message": {"role": "assistant", "content": "hello"}}],
    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
}


def make_provider(handler) -> OpenAICompatibleProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatibleProvider(
        "openai",
        base_url="https://example.test/v1/",
        api_key="sk-very-secret",
        model="configured-model",
        client=client,
    )


async def test_success_sends_expected_request():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=OK_BODY)

    response = await make_provider(handler).complete(REQUEST)

    assert response.choices[0].message.content == "hello"
    assert seen["url"] == "https://example.test/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-very-secret"
    assert seen["body"]["model"] == "configured-model"  # provider's own model, not "auto"
    assert seen["body"]["max_tokens"] == 20
    assert "stream" not in seen["body"]


async def test_null_usage_is_accepted():
    body = {**OK_BODY, "usage": None}
    response = await make_provider(lambda r: httpx.Response(200, json=body)).complete(REQUEST)
    assert response.usage.total_tokens == 0


@pytest.mark.parametrize("status", [401, 403, 429, 500, 502, 503])
async def test_provider_side_errors_are_retryable(status):
    provider = make_provider(lambda r: httpx.Response(status, json={"error": "nope"}))
    with pytest.raises(ProviderError) as info:
        await provider.complete(REQUEST)
    assert info.value.retryable is True
    assert info.value.status_code == status


@pytest.mark.parametrize("status", [400, 404, 413, 422])
async def test_bad_request_errors_are_not_retryable(status):
    provider = make_provider(lambda r: httpx.Response(status, json={"error": "bad"}))
    with pytest.raises(ProviderError) as info:
        await provider.complete(REQUEST)
    assert info.value.retryable is False


async def test_timeout_is_retryable():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ProviderError) as info:
        await make_provider(handler).complete(REQUEST)
    assert info.value.retryable is True


async def test_network_error_is_retryable():
    def handler(request):
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(ProviderError) as info:
        await make_provider(handler).complete(REQUEST)
    assert info.value.retryable is True


async def test_invalid_json_is_a_retryable_error():
    provider = make_provider(lambda r: httpx.Response(200, content=b"<html>oops</html>"))
    with pytest.raises(ProviderError) as info:
        await provider.complete(REQUEST)
    assert info.value.retryable is True


async def test_secrets_and_bodies_never_appear_in_error_messages():
    provider = make_provider(lambda r: httpx.Response(401, text="bad key sk-very-secret"))
    with pytest.raises(ProviderError) as info:
        await provider.complete(REQUEST)
    assert "sk-very-secret" not in str(info.value)


async def test_extra_request_and_message_fields_are_forwarded():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=OK_BODY)

    request = ChatCompletionRequest.model_validate(
        {
            "messages": [
                {"role": "developer", "content": "be brief"},
                {"role": "tool", "content": "42", "tool_call_id": "call_1"},
                {"role": "user", "content": [{"type": "text", "text": "hi"}]},
            ],
            "top_p": 0.5,
            "tools": [{"type": "function", "function": {"name": "f"}}],
        }
    )
    await make_provider(handler).complete(request)

    body = seen["body"]
    assert body["top_p"] == 0.5
    assert body["tools"][0]["function"]["name"] == "f"
    assert body["messages"][1]["tool_call_id"] == "call_1"
    assert body["messages"][2]["content"] == [{"type": "text", "text": "hi"}]


async def test_tool_calls_in_the_reply_are_preserved():
    reply = {
        **OK_BODY,
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{"id": "c1", "type": "function"}],
                },
            }
        ],
    }
    response = await make_provider(lambda r: httpx.Response(200, json=reply)).complete(REQUEST)
    dumped = response.model_dump(mode="json")
    assert dumped["choices"][0]["message"]["tool_calls"][0]["id"] == "c1"
