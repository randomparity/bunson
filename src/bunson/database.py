from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from bunson.config import validate_database_url


class Base(DeclarativeBase):
    """Declarative base shared by runtime models and Alembic."""


def create_database_engine(database_url: str) -> AsyncEngine:
    """Create an async engine after validating its SQLAlchemy driver."""
    return create_async_engine(validate_database_url(database_url))
