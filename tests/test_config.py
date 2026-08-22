from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from bunson.config import Settings, load_settings


@pytest.fixture(autouse=True)
def clear_settings_cache() -> Iterator[None]:
    load_settings.cache_clear()
    yield
    load_settings.cache_clear()


def test_settings_default_to_local_psycopg_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BUNSON_DATABASE_URL", raising=False)

    settings = load_settings()

    assert settings.database_url == "postgresql+psycopg://localhost:5432/bunson"


def test_settings_read_database_url_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    database_url = "postgresql+psycopg://database.example/bunson"
    monkeypatch.setenv("BUNSON_DATABASE_URL", database_url)

    assert load_settings().database_url == database_url


def test_settings_accept_bracketed_ipv6_host() -> None:
    database_url = "postgresql+psycopg://[::1]/bunson"

    assert Settings(database_url=database_url).database_url == database_url


def test_settings_loader_is_cached_until_explicitly_cleared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BUNSON_DATABASE_URL", "postgresql+psycopg://first/bunson")
    first = load_settings()
    monkeypatch.setenv("BUNSON_DATABASE_URL", "postgresql+psycopg://second/bunson")

    assert load_settings() is first

    load_settings.cache_clear()
    assert load_settings().database_url == "postgresql+psycopg://second/bunson"


def test_settings_reject_wrong_driver_without_leaking_credentials() -> None:
    userinfo_value = "do-not-leak"

    with pytest.raises(ValidationError) as error:
        Settings(database_url=f"postgresql+asyncpg://user:{userinfo_value}@localhost/bunson")

    assert "database_url" in str(error.value)
    assert "postgresql+psycopg" in str(error.value)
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
def test_settings_reject_malformed_database_destination(database_url: str) -> None:
    with pytest.raises(ValidationError) as error:
        Settings(database_url=database_url)

    assert "database_url" in str(error.value)
    assert "do-not-leak" not in str(error.value)


def test_settings_reject_dangling_credentials_without_leaking_them() -> None:
    credential = "".join(("do", "-not", "-leak"))

    with pytest.raises(ValidationError) as error:
        Settings(database_url=f"postgresql+psycopg://user:{credential}@")

    assert credential not in str(error.value)
