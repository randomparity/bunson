from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from bunson.config import PSYCOPG_DRIVER


class Base(DeclarativeBase):
    """Declarative base shared by runtime models and Alembic."""


def create_database_engine(database_url: str) -> AsyncEngine:
    """Create an async engine after validating its SQLAlchemy driver."""
    if database_url.partition("://")[0] != PSYCOPG_DRIVER:
        raise ValueError("database URL must use the postgresql+psycopg driver")
    return create_async_engine(database_url)
