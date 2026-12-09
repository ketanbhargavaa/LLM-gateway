import pytest

from app.providers.base import ProviderError
from app.providers.mock_provider import MockProvider
from app.schemas import ChatCompletionRequest, ChatMessage

REQUEST = ChatCompletionRequest(messages=[ChatMessage(role="user", content="hello there")])


async def test_returns_openai_shaped_response():
    response = await MockProvider("m").complete(REQUEST)
    assert response.choices[0].message.content == "[m] You said: hello there"
    assert response.usage.total_tokens == response.usage.prompt_tokens + (
        response.usage.completion_tokens
    )


async def test_failure_rate_one_always_fails():
    provider = MockProvider("m", failure_rate=1.0)
    with pytest.raises(ProviderError) as info:
        await provider.complete(REQUEST)
    assert info.value.retryable is True


async def test_set_down_and_up():
    provider = MockProvider("m")
    provider.set_down()
    with pytest.raises(ProviderError):
        await provider.complete(REQUEST)
    provider.set_down(False)
    assert (await provider.complete(REQUEST)).model == "m-model"
