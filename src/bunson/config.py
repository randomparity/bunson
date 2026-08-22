from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PSYCOPG_DRIVER = "postgresql+psycopg"


class Settings(BaseSettings):
    """Validated process-wide runtime settings."""

    model_config = SettingsConfigDict(
        env_prefix="BUNSON_",
        hide_input_in_errors=True,
    )

    database_url: str = "postgresql+psycopg://localhost:5432/bunson"

    @field_validator("database_url")
    @classmethod
    def require_async_psycopg(cls, database_url: str) -> str:
        if database_url.partition("://")[0] != PSYCOPG_DRIVER:
            raise ValueError("database_url must use the postgresql+psycopg driver")
        return database_url


@lru_cache(maxsize=1)
def load_settings() -> Settings:
    """Load and cache the validated runtime settings."""
    return Settings()
