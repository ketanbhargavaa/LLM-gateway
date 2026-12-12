from functools import lru_cache
from typing import Any, Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "llm-gateway"
    environment: str = "dev"
    log_level: str = "INFO"
    # "json" = one JSON object per line (for log aggregation); "text" = readable, for local use.
    log_format: Literal["json", "text"] = "json"

    # --- providers (Phase 1) ---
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

    # --- storage (Phase 2) ---
    # SQLite by default so the project runs without Docker; use Postgres in production:
    #   postgresql+asyncpg://user:password@host:5432/dbname
    database_url: str = "sqlite+aiosqlite:///./gateway.db"
    # Empty = in-memory store (single process only). Set to use Redis, e.g. redis://localhost:6379/0
    redis_url: str | None = None
    redis_max_connections: int = 100
    # Per-command timeout. Rate limiting and the cache fail open after this, so keep it short.
    redis_timeout_seconds: float = 1.0
    # For tests and quick experiments only. Real deployments use `alembic upgrade head`.
    create_tables_on_startup: bool = False

    # --- auth and limits ---
    # Protects /admin/* and /providers/status. Admin endpoints are disabled while unset.
    admin_api_key: SecretStr | None = None
    default_rate_limit_per_minute: int = 60

    # --- cache and pricing ---
    cache_enabled: bool = True
    # "deterministic": cache only requests with temperature=0. "all": cache every request.
    cache_mode: Literal["deterministic", "all"] = "deterministic"
    cache_ttl_seconds: int = 3600
    pricing_file: str = "pricing.json"

    @field_validator(
        "openai_api_key",
        "gemini_api_key",
        "xai_api_key",
        "admin_api_key",
        "openai_model",
        "gemini_model",
        "xai_model",
        "redis_url",
        mode="before",
    )
    @classmethod
    def _empty_string_means_unset(cls, value: Any) -> Any:
        return None if value == "" else value

    @property
    def provider_names(self) -> list[str]:
        return [n.strip().lower() for n in self.provider_order.split(",") if n.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
