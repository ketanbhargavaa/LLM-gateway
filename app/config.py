from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "llm-gateway"
    environment: str = "dev"
    log_level: str = "INFO"

    # "mock" needs no API keys; "live" calls the real providers.
    provider_mode: Literal["mock", "live"] = "mock"
    # Priority order, comma separated. Names: openai, gemini, grok.
    provider_order: str = "openai,gemini,grok"
    provider_timeout_seconds: float = 30.0

    breaker_failure_threshold: int = 3
    breaker_cooldown_seconds: float = 30.0

    # Mock mode: the first provider is the "primary" and can be made to fail for demos.
    mock_latency_ms: int = 50
    mock_primary_failure_rate: float = 0.0

    # Live mode. Model names are not hardcoded because providers retire them often:
    # check each provider's docs and set the *_MODEL variables yourself.
    openai_api_key: SecretStr | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str | None = None

    gemini_api_key: SecretStr | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    gemini_model: str | None = None

    xai_api_key: SecretStr | None = None
    xai_base_url: str = "https://api.x.ai/v1"
    xai_model: str | None = None

    @property
    def provider_names(self) -> list[str]:
        return [n.strip().lower() for n in self.provider_order.split(",") if n.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
