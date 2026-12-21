from decimal import Decimal
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]
LlmProviderName = Literal["gemini", "fake"]


class Settings(BaseSettings):
    """Runtime configuration, read only from environment variables (or a local .env)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    environment: Environment = "development"
    log_level: str = "INFO"

    # The application connects with a least-privilege role. Migrations use a separate
    # owner role so the running API can never alter or drop tables.
    database_url: SecretStr
    migration_database_url: SecretStr | None = None

    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")

    frontend_origin: str = "http://localhost:3000"

    session_cookie_name: str = "cl_session"
    session_ttl_hours: int = Field(default=24 * 7, ge=1, le=24 * 30)
    cookie_secure: bool = True

    # Shared with the frontend proxy. When set, every /api request except health checks
    # must carry it, so the API cannot be called directly, bypassing the frontend.
    proxy_shared_secret: SecretStr | None = None

    login_max_attempts: int = Field(default=10, ge=1)
    login_window_seconds: int = Field(default=15 * 60, ge=1)
    register_max_attempts: int = Field(default=5, ge=1)
    register_window_seconds: int = Field(default=60 * 60, ge=1)

    # Uploads. Next.js buffers at most ~10 MB of a proxied body by default, and Vercel
    # needs VERCEL_SUPPORT_LARGE_REQUEST_BODY=1 above 4.5 MB (see docs/environment.md).
    max_upload_mb: int = Field(default=10, ge=1, le=20)
    max_pages: int = Field(default=500, ge=1, le=5000)
    max_documents_per_user: int = Field(default=200, ge=1)
    upload_max_attempts: int = Field(default=30, ge=1)
    upload_window_seconds: int = Field(default=60 * 60, ge=1)

    # PDF parsing runs in a separate process with these limits, so a hostile or broken
    # file cannot hang or exhaust the service.
    parse_timeout_seconds: int = Field(default=90, ge=5, le=600)
    parse_memory_mb: int = Field(default=768, ge=128, le=4096)

    # Model provider for embeddings and answers. "fake" is a deterministic offline
    # stand-in for tests and local work; production requires "gemini".
    llm_provider: LlmProviderName | None = None
    gemini_api_key: SecretStr | None = None
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_answer_model: str = "gemini-3.1-flash-lite"
    gemini_timeout_seconds: int = Field(default=60, ge=5, le=300)
    embedding_batch_size: int = Field(default=50, ge=1, le=100)

    # Prices in USD per million tokens, used to estimate cost. Check them against the
    # provider's current price list when changing models.
    embedding_price_per_mtok: Decimal = Decimal("0.15")
    answer_input_price_per_mtok: Decimal = Decimal("0.25")
    answer_output_price_per_mtok: Decimal = Decimal("1.50")

    # Usage limits. A "day" runs midnight to midnight in this time zone.
    daily_token_limit: int = Field(default=200_000, ge=1)
    usage_timezone: str = "Asia/Dhaka"

    # Questions.
    question_max_attempts: int = Field(default=20, ge=1)
    question_window_seconds: int = Field(default=60, ge=1)
    max_question_chars: int = Field(default=1000, ge=10, le=4000)
    retrieval_candidates: int = Field(default=30, ge=5, le=200)
    answer_passages: int = Field(default=8, ge=1, le=20)

    # Ingestion worker. On hosts without free background workers (Render free tier),
    # run it inside the API process instead.
    worker_in_process: bool = False
    worker_sweep_seconds: int = Field(default=900, ge=10)
    worker_max_attempts: int = Field(default=3, ge=1, le=10)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def resolved_llm_provider(self) -> LlmProviderName:
        if self.llm_provider is not None:
            return self.llm_provider
        return "gemini" if self.gemini_api_key else "fake"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def proxy_secret(self) -> str | None:
        return self.proxy_shared_secret.get_secret_value() if self.proxy_shared_secret else None

    @property
    def sqlalchemy_url(self) -> str:
        return _with_psycopg_driver(self.database_url.get_secret_value())

    @property
    def sqlalchemy_migration_url(self) -> str:
        url = self.migration_database_url or self.database_url
        return _with_psycopg_driver(url.get_secret_value())

    @property
    def usage_zone(self) -> ZoneInfo:
        return ZoneInfo(self.usage_timezone)

    @model_validator(mode="after")
    def _enforce_production_safety(self) -> "Settings":
        if self.is_production:
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            if not self.frontend_origin.startswith("https://"):
                raise ValueError("FRONTEND_ORIGIN must use https in production")
            secret = self.proxy_shared_secret
            if secret is None or len(secret.get_secret_value()) < 32:
                raise ValueError("PROXY_SHARED_SECRET of at least 32 characters is required")
            if self.resolved_llm_provider != "gemini" or not self.gemini_api_key:
                raise ValueError("Production requires LLM_PROVIDER=gemini and GEMINI_API_KEY")
        return self


def _with_psycopg_driver(url: str) -> str:
    """Accept plain postgres URLs (as Neon and Render provide them) and select psycopg 3."""
    for prefix in ("postgresql+psycopg://", "postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    raise ValueError("Database URL must start with postgresql:// or postgres://")


@lru_cache
def get_settings() -> Settings:
    return Settings()
