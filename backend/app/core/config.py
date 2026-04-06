from functools import lru_cache
from pathlib import Path

from pydantic import Field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Centralized runtime settings.

    In production, these values should come from environment variables
    (or Docker secrets for sensitive values).
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ClipForge API"
    environment: str = Field(default="development")
    api_prefix: str = "/api"

    # Use PostgreSQL DSN form, for example:
    # postgresql+psycopg2://clipforge:clipforge@db:5432/clipforge
    database_url: PostgresDsn

    redis_url: str = "redis://localhost:6379/0"

    jwt_secret_key: str = "change-this-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24

    uploads_dir: Path = Path("uploads")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cache settings for the process lifetime to avoid re-parsing env repeatedly."""
    return Settings()
