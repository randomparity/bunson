import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

import bunson.database
from bunson.database import Base, create_database_engine


def test_base_exposes_core_schema_metadata() -> None:
    assert {"sites", "zones", "backends", "secrets", "credential_verifiers"} <= set(
        Base.metadata.tables
    )


def test_database_factory_rejects_wrong_driver_before_allocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allocated = False

    def record_allocation(*args: object, **kwargs: object) -> None:
        nonlocal allocated
        allocated = True

    monkeypatch.setattr(bunson.database, "create_async_engine", record_allocation)

    with pytest.raises(ValueError, match=r"postgresql\+psycopg"):
        create_database_engine("postgresql+asyncpg://localhost/bunson")

    assert allocated is False


def test_database_factory_rejection_does_not_leak_credentials() -> None:
    userinfo_value = "do-not-leak"

    with pytest.raises(ValueError) as error:
        create_database_engine(f"sqlite+aiosqlite://user:{userinfo_value}@localhost/bunson")

    assert userinfo_value not in str(error.value)


@pytest.mark.parametrize(
    "database_url",
    [
        "postgresql+psycopg://",
        "postgresql+psycopg://bad host/bunson",
        "postgresql+psycopg://[bad/bunson",
        "postgresql+psycopg://]/bunson",
        "postgresql+psycopg://localhost/",
    ],
)
def test_database_factory_rejects_malformed_destination_before_allocation(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    allocated = False

    def record_allocation(*args: object, **kwargs: object) -> None:
        nonlocal allocated
        allocated = True

    monkeypatch.setattr(bunson.database, "create_async_engine", record_allocation)

    with pytest.raises(ValueError) as error:
        create_database_engine(database_url)

    assert "do-not-leak" not in str(error.value)
    assert allocated is False


def test_database_factory_rejects_dangling_credentials_without_leaking_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credential = "".join(("do", "-not", "-leak"))
    allocated = False

    def record_allocation(*args: object, **kwargs: object) -> None:
        nonlocal allocated
        allocated = True

    monkeypatch.setattr(bunson.database, "create_async_engine", record_allocation)

    with pytest.raises(ValueError) as error:
        create_database_engine(f"postgresql+psycopg://user:{credential}@")

    assert credential not in str(error.value)
    assert allocated is False


@pytest.mark.asyncio
async def test_postgres_engine_executes_query(postgres_engine: AsyncEngine) -> None:
    async with postgres_engine.connect() as connection:
        result = await connection.execute(text("SELECT 1"))

    assert result.scalar_one() == 1
