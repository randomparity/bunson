import os
import pathlib
import subprocess
import sys

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from bunson.database import Base

ROOT = pathlib.Path(__file__).parents[1]


EXPECTED_TABLES = {
    "alembic_version",
    "sites",
    "zones",
    "site_zone_memberships",
    "backends",
    "users",
    "groups",
    "user_group_memberships",
    "audit_logs",
    "secrets",
    "credential_verifiers",
    "idempotency_records",
}


def _run_alembic(postgres_url: str, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["BUNSON_DATABASE_URL"] = postgres_url
    result = subprocess.run(  # noqa: S603 - fixed interpreter and Alembic module
        [sys.executable, "-m", "alembic", *arguments],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_core_migration_upgrades_and_downgrades_empty_database(postgres_url: str) -> None:
    _run_alembic(postgres_url, "upgrade", "head")
    engine = create_engine(postgres_url)
    try:
        schema = inspect(engine)
        assert set(schema.get_table_names()) == EXPECTED_TABLES
        assert {column["name"] for column in schema.get_columns("secrets")} >= {
            "ciphertext",
            "nonce",
            "key_version",
        }
        assert "ciphertext" not in {
            column["name"] for column in schema.get_columns("credential_verifiers")
        }
        backend_foreign_keys = schema.get_foreign_keys("backends")
        assert any(key["referred_table"] == "zones" for key in backend_foreign_keys)
        with engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    finally:
        engine.dispose()

    _run_alembic(postgres_url, "downgrade", "base")
    engine = create_engine(postgres_url)
    try:
        assert inspect(engine).get_table_names() == ["alembic_version"]
    finally:
        engine.dispose()
