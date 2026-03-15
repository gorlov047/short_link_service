from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Short Link Service"
    api_prefix: str = "/api"
    base_url: str = "http://localhost:8000"
    secret_key: str = Field(default="change-me", min_length=16)
    access_token_expire_minutes: int = 60 * 24
    database_url: str = "postgresql+asyncpg://postgres:postgres@db:5432/short_link"
    redis_url: str = "redis://redis:6379/0"
    default_unused_days: int = 30
    cache_ttl_seconds: int = 300


@lru_cache
def get_settings() -> Settings:
    return Settings()
