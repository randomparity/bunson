from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

PSYCOPG_DRIVER = "postgresql+psycopg"


def validate_database_url(database_url: str) -> str:
    """Validate the database destination without including it in errors."""
    try:
        url = make_url(database_url)
    except ArgumentError as error:
        raise ValueError("database_url must be a valid SQLAlchemy URL") from error
    if url.drivername != PSYCOPG_DRIVER:
        raise ValueError("database_url must use the postgresql+psycopg driver")
    if (
        not url.host
        or any(character.isspace() for character in url.host)
        or "[" in url.host
        or "]" in url.host
    ):
        raise ValueError("database_url must include a valid host")
    if not url.database:
        raise ValueError("database_url must include a database name")
    return database_url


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
        return validate_database_url(database_url)


@lru_cache(maxsize=1)
def load_settings() -> Settings:
    """Load and cache the validated runtime settings."""
    return Settings()
