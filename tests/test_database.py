import pytest

import bunson.database
from bunson.database import Base, create_database_engine


def test_base_exposes_empty_metadata() -> None:
    assert Base.metadata.tables == {}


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
