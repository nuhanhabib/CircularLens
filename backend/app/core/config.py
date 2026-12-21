from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]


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
