import os
from collections.abc import AsyncIterator, Iterator

import pytest
import pytest_asyncio
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.community.postgres import PostgresContainer

from bunson.database import create_database_engine


def _psycopg_url(database_url: str) -> str:
    return (
        make_url(database_url)
        .set(drivername="postgresql+psycopg")
        .render_as_string(hide_password=False)
    )


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    configured_url = os.getenv("TEST_DATABASE_URL")
    if configured_url is not None:
        yield _psycopg_url(configured_url)
        return

    with PostgresContainer(
        "postgres:17-alpine@sha256:18cfe3ef5e6815560c98237d6216d1e5119702fb0f3894c8785dd58b8bbe5d73"
    ) as postgres:
        yield _psycopg_url(postgres.get_connection_url())


@pytest_asyncio.fixture
async def postgres_engine(postgres_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_database_engine(postgres_url)
    try:
        yield engine
    finally:
        await engine.dispose()
