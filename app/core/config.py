from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Ignore unrelated env vars (e.g. AWS_*), so shared .env edits don't crash the gateway.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "fsc-api-gateway"
    APP_VERSION: str = "0.1.0"
    APP_ENV: Literal["local", "dev", "prod"] = "local"

    USER_SERVICE_URL: str = "http://127.0.0.1:8001"
    VEHICLE_SERVICE_URL: str = "http://127.0.0.1:8000"
    NOTIFICATION_SERVICE_URL: str = "http://127.0.0.1:8002"
    ORDER_SERVICE_URL: str = "http://127.0.0.1:8003"

    NOTIFICATION_INTERNAL_API_KEY: str = ""

    PROXY_TIMEOUT_SEC: float = 60.0
    CORS_ORIGINS: str = ""

    # --- JWT edge auth (same secret/algorithm as fsc-user-microservice access tokens) ---
    JWT_AUTH_ENABLED: bool = True
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"

    # Comma-separated extra exact paths (beyond built-in auth exemptions)
    AUTH_EXEMPT_PATHS_EXTRA: str = ""
    # Comma-separated path prefixes: if request path starts with any, skip JWT
    AUTH_EXEMPT_PREFIXES_EXTRA: str = ""

    # --- Rate limiting (spec) ---
    RATE_LIMIT_ENABLED: bool = False
    RATE_LIMIT_RPS: float = 10.0
    RATE_LIMIT_BURST: int = 20
    RATE_LIMIT_REDIS_URL: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[arg-type]


settings = get_settings()
