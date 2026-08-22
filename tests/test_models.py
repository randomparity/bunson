import pytest
from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.sql.schema import CallableColumnDefault

from bunson.database import Base
from bunson.identifiers import uuid7
from bunson.models import CredentialVerifier, Secret, Site

UUID_VERSION = 7

EXPECTED_TABLES = {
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


def test_metadata_contains_complete_core_schema() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_zone_is_primary_backend_scope() -> None:
    backend = Base.metadata.tables["backends"]
    zone = Base.metadata.tables["zones"]
    memberships = Base.metadata.tables["site_zone_memberships"]

    assert "zone_id" in backend.c
    assert "site_id" not in backend.c
    assert {foreign_key.target_fullname for foreign_key in backend.c.zone_id.foreign_keys} == {
        "zones.id"
    }
    assert "site_id" not in zone.c
    assert {foreign_key.target_fullname for foreign_key in memberships.c.site_id.foreign_keys} == {
        "sites.id"
    }
    assert {foreign_key.target_fullname for foreign_key in memberships.c.zone_id.foreign_keys} == {
        "zones.id"
    }


def test_configuration_targets_are_bounded_opaque_references() -> None:
    zone = Base.metadata.tables["zones"]
    backend = Base.metadata.tables["backends"]

    assert "ipam_config_reference_id" in zone.c
    assert "ipam_config" not in zone.c
    assert "config_reference_id" in backend.c
    assert "config" not in backend.c


def test_secret_and_verifier_are_structurally_separate() -> None:
    assert {"ciphertext", "nonce", "key_version"} <= set(Secret.__table__.c.keys())
    assert "verifier_hash" not in Secret.__table__.c
    assert "verifier_hash" in CredentialVerifier.__table__.c
    assert {"ciphertext", "nonce", "key_version"}.isdisjoint(CredentialVerifier.__table__.c)


def test_idempotency_identity_is_unique() -> None:
    table = Base.metadata.tables["idempotency_records"]
    unique_columns = {
        tuple(constraint.columns.keys())
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }

    assert ("principal_id", "endpoint", "key") in unique_columns


def test_closed_values_use_reversible_check_constraints() -> None:
    for table_name in ("zones", "backends", "users", "audit_logs", "secrets"):
        assert any(
            isinstance(constraint, CheckConstraint)
            for constraint in Base.metadata.tables[table_name].constraints
        )


def test_every_entity_uses_uuid7_default() -> None:
    association_tables = {"site_zone_memberships", "user_group_memberships"}
    for table_name in EXPECTED_TABLES - association_tables:
        column = Base.metadata.tables[table_name].c.id
        assert column.primary_key
        assert isinstance(column.default, CallableColumnDefault)
        assert getattr(column.default.arg, "__wrapped__", None) is uuid7


@pytest.mark.asyncio
async def test_insert_assigns_uuid7_identifier(postgres_engine: AsyncEngine) -> None:
    async with postgres_engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        async with AsyncSession(postgres_engine) as session:
            site = Site(name="lab-a", timezone="UTC", contact=None)
            session.add(site)
            await session.flush()

            assert site.id.version == UUID_VERSION
    finally:
        async with postgres_engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
