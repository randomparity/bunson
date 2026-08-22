import datetime
import uuid
from typing import Annotated

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Table,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from bunson.database import Base
from bunson.identifiers import uuid7

UUIDPrimaryKey = Annotated[
    uuid.UUID, mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
]

user_group_memberships = Table(
    "user_group_memberships",
    Base.metadata,
    Column(
        "user_id", UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    ),
    Column(
        "group_id",
        UUID(as_uuid=True),
        ForeignKey("groups.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)

site_zone_memberships = Table(
    "site_zone_memberships",
    Base.metadata,
    Column(
        "site_id", UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True
    ),
    Column(
        "zone_id", UUID(as_uuid=True), ForeignKey("zones.id", ondelete="CASCADE"), primary_key=True
    ),
)


class Site(Base):
    __tablename__ = "sites"

    id: Mapped[UUIDPrimaryKey]
    name: Mapped[str] = mapped_column(String(255), unique=True)
    timezone: Mapped[str] = mapped_column(String(255))
    contact: Mapped[str | None] = mapped_column(String(255))


class Zone(Base):
    __tablename__ = "zones"
    __table_args__ = (
        CheckConstraint("kind IN ('dedicated', 'shared')", name="ck_zones_kind"),
        CheckConstraint(
            "addressing_mode IN ('pool', 'external_dhcp', 'netbox')",
            name="ck_zones_addressing_mode",
        ),
        UniqueConstraint("name", name="uq_zones_name"),
    )

    id: Mapped[UUIDPrimaryKey]
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(32))
    addressing_mode: Mapped[str] = mapped_column(String(32))
    ipam_config_reference_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    dns_domain: Mapped[str | None] = mapped_column(String(255))
    owns_boot_network: Mapped[bool] = mapped_column(Boolean, default=False)


class Backend(Base):
    __tablename__ = "backends"
    __table_args__ = (
        CheckConstraint("kind IN ('hmc', 'x86')", name="ck_backends_kind"),
        UniqueConstraint("zone_id", "name", name="uq_backends_zone_name"),
    )

    id: Mapped[UUIDPrimaryKey]
    zone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("zones.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(32))
    config_reference_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("kind IN ('human', 'agent')", name="ck_users_kind"),
        UniqueConstraint("issuer", "subject", name="uq_users_issuer_subject"),
    )

    id: Mapped[UUIDPrimaryKey]
    issuer: Mapped[str] = mapped_column(String(2048))
    subject: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(32))


class Group(Base):
    __tablename__ = "groups"
    __table_args__ = (
        UniqueConstraint("issuer", "external_id", name="uq_groups_issuer_external_id"),
    )

    id: Mapped[UUIDPrimaryKey]
    issuer: Mapped[str] = mapped_column(String(2048))
    external_id: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(255))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            "client_class IN ('cli', 'mcp', 'http', 'internal-worker', "
            "'agent-system', 'local-admin')",
            name="ck_audit_logs_client_class",
        ),
        Index("ix_audit_logs_created_at", "created_at"),
        Index("ix_audit_logs_target", "target_kind", "target_id"),
    )

    id: Mapped[UUIDPrimaryKey]
    actor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    client_class: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(255))
    target_kind: Mapped[str] = mapped_column(String(64))
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    diff_summary: Mapped[dict[str, object]] = mapped_column(JSON)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))


class Secret(Base):
    __tablename__ = "secrets"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('hmc', 'ipmi', 'nim', 'netbox', 'oidc_client', 'runner_ssh')",
            name="ck_secrets_kind",
        ),
        CheckConstraint("key_version >= 0", name="ck_secrets_key_version"),
        Index("ix_secrets_scope", "scope_kind", "scope_id"),
    )

    id: Mapped[UUIDPrimaryKey]
    kind: Mapped[str] = mapped_column(String(32))
    scope_kind: Mapped[str] = mapped_column(String(64))
    scope_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    key_version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    rotated_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))


class CredentialVerifier(Base):
    __tablename__ = "credential_verifiers"
    __table_args__ = (Index("ix_credential_verifiers_expires_at", "expires_at"),)

    id: Mapped[UUIDPrimaryKey]
    verifier_hash: Mapped[bytes] = mapped_column(LargeBinary)
    algo: Mapped[str] = mapped_column(String(64))
    scope: Mapped[dict[str, object]] = mapped_column(JSON)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    single_use: Mapped[bool] = mapped_column(Boolean, default=False)
    consumed_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "principal_id", "endpoint", "key", name="uq_idempotency_principal_endpoint_key"
        ),
        CheckConstraint(
            "response_status BETWEEN 100 AND 599", name="ck_idempotency_response_status"
        ),
        Index("ix_idempotency_records_expires_at", "expires_at"),
    )

    id: Mapped[UUIDPrimaryKey]
    key: Mapped[str] = mapped_column(String(255))
    principal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    endpoint: Mapped[str] = mapped_column(String(2048))
    request_fingerprint: Mapped[str] = mapped_column(String(255))
    response_status: Mapped[int] = mapped_column(Integer)
    response_body: Mapped[dict[str, object]] = mapped_column(JSON)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
