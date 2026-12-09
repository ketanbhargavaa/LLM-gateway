import httpx
import pytest

from app.config import Settings
from app.core.factory import build_providers
from app.providers.mock_provider import MockProvider
from app.providers.openai_compat import OpenAICompatibleProvider


def settings(**kwargs) -> Settings:
    return Settings(_env_file=None, **kwargs)


def test_mock_mode_builds_one_mock_per_name_and_only_primary_fails():
    providers = build_providers(settings(mock_primary_failure_rate=0.5), httpx.AsyncClient())
    assert [p.name for p in providers] == ["mock-openai", "mock-gemini", "mock-grok"]
    assert all(isinstance(p, MockProvider) for p in providers)
    assert [p.failure_rate for p in providers] == [0.5, 0.0, 0.0]


def test_live_mode_skips_providers_without_keys():
    providers = build_providers(
        settings(provider_mode="live", openai_api_key="k", openai_model="m"), httpx.AsyncClient()
    )
    assert [p.name for p in providers] == ["openai"]
    assert isinstance(providers[0], OpenAICompatibleProvider)


def test_live_mode_requires_a_model_when_key_is_set():
    with pytest.raises(ValueError, match="GEMINI_MODEL"):
        build_providers(settings(provider_mode="live", gemini_api_key="k"), httpx.AsyncClient())


def test_live_mode_without_any_key_fails_clearly():
    with pytest.raises(ValueError, match="no provider has an API key"):
        build_providers(settings(provider_mode="live"), httpx.AsyncClient())


def test_unknown_provider_name_rejected():
    with pytest.raises(ValueError, match="Unknown"):
        build_providers(settings(provider_order="openai,claude"), httpx.AsyncClient())
