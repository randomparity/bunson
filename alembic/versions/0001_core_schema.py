"""Create the core Bunson schema.

Revision ID: 0001
Revises:
Create Date: 2026-08-22
"""

from collections.abc import Sequence
from typing import cast

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID_TYPE = cast(sa.types.TypeEngine[object], postgresql.UUID(as_uuid=True))


def _id_column() -> sa.Column[object]:
    return sa.Column("id", UUID_TYPE, primary_key=True, nullable=False)


def upgrade() -> None:
    op.create_table(
        "sites",
        _id_column(),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("timezone", sa.String(255), nullable=False),
        sa.Column("contact", sa.String(255), nullable=True),
        sa.UniqueConstraint("name", name="uq_sites_name"),
    )
    op.create_table(
        "zones",
        _id_column(),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("addressing_mode", sa.String(32), nullable=False),
        sa.Column("ipam_config_reference_id", UUID_TYPE, nullable=True),
        sa.Column("dns_domain", sa.String(255), nullable=True),
        sa.Column("owns_boot_network", sa.Boolean(), nullable=False),
        sa.CheckConstraint("kind IN ('dedicated', 'shared')", name="ck_zones_kind"),
        sa.CheckConstraint(
            "addressing_mode IN ('pool', 'external_dhcp', 'netbox')",
            name="ck_zones_addressing_mode",
        ),
        sa.UniqueConstraint("name", name="uq_zones_name"),
    )
    op.create_table(
        "site_zone_memberships",
        sa.Column("site_id", UUID_TYPE, nullable=False),
        sa.Column("zone_id", UUID_TYPE, nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["zone_id"], ["zones.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("site_id", "zone_id"),
    )
    op.create_table(
        "backends",
        _id_column(),
        sa.Column("zone_id", UUID_TYPE, nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("config_reference_id", UUID_TYPE, nullable=True),
        sa.CheckConstraint("kind IN ('hmc', 'x86')", name="ck_backends_kind"),
        sa.ForeignKeyConstraint(["zone_id"], ["zones.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("zone_id", "name", name="uq_backends_zone_name"),
    )
    op.create_table(
        "users",
        _id_column(),
        sa.Column("issuer", sa.String(2048), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.CheckConstraint("kind IN ('human', 'agent')", name="ck_users_kind"),
        sa.UniqueConstraint("issuer", "subject", name="uq_users_issuer_subject"),
    )
    op.create_table(
        "groups",
        _id_column(),
        sa.Column("issuer", sa.String(2048), nullable=False),
        sa.Column("external_id", sa.String(255), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.UniqueConstraint("issuer", "external_id", name="uq_groups_issuer_external_id"),
    )
    op.create_table(
        "user_group_memberships",
        sa.Column("user_id", UUID_TYPE, nullable=False),
        sa.Column("group_id", UUID_TYPE, nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "group_id"),
    )
    op.create_table(
        "audit_logs",
        _id_column(),
        sa.Column("actor_id", UUID_TYPE, nullable=False),
        sa.Column("client_class", sa.String(32), nullable=False),
        sa.Column("action", sa.String(255), nullable=False),
        sa.Column("target_kind", sa.String(64), nullable=False),
        sa.Column("target_id", UUID_TYPE, nullable=False),
        sa.Column("diff_summary", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "client_class IN ('cli', 'mcp', 'http', 'internal-worker', "
            "'agent-system', 'local-admin')",
            name="ck_audit_logs_client_class",
        ),
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])
    op.create_index("ix_audit_logs_target", "audit_logs", ["target_kind", "target_id"])
    op.create_table(
        "secrets",
        _id_column(),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("scope_kind", sa.String(64), nullable=False),
        sa.Column("scope_id", UUID_TYPE, nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("nonce", sa.LargeBinary(), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "kind IN ('hmc', 'ipmi', 'nim', 'netbox', 'oidc_client', 'runner_ssh')",
            name="ck_secrets_kind",
        ),
        sa.CheckConstraint("key_version >= 0", name="ck_secrets_key_version"),
    )
    op.create_index("ix_secrets_scope", "secrets", ["scope_kind", "scope_id"])
    op.create_table(
        "credential_verifiers",
        _id_column(),
        sa.Column("verifier_hash", sa.LargeBinary(), nullable=False),
        sa.Column("algo", sa.String(64), nullable=False),
        sa.Column("scope", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("single_use", sa.Boolean(), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_credential_verifiers_expires_at", "credential_verifiers", ["expires_at"])
    op.create_table(
        "idempotency_records",
        _id_column(),
        sa.Column("key", sa.String(255), nullable=False),
        sa.Column("principal_id", UUID_TYPE, nullable=False),
        sa.Column("endpoint", sa.String(2048), nullable=False),
        sa.Column("request_fingerprint", sa.String(255), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_body", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "response_status BETWEEN 100 AND 599", name="ck_idempotency_response_status"
        ),
        sa.UniqueConstraint(
            "principal_id", "endpoint", "key", name="uq_idempotency_principal_endpoint_key"
        ),
    )
    op.create_index("ix_idempotency_records_expires_at", "idempotency_records", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_idempotency_records_expires_at", table_name="idempotency_records")
    op.drop_table("idempotency_records")
    op.drop_index("ix_credential_verifiers_expires_at", table_name="credential_verifiers")
    op.drop_table("credential_verifiers")
    op.drop_index("ix_secrets_scope", table_name="secrets")
    op.drop_table("secrets")
    op.drop_index("ix_audit_logs_target", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_table("user_group_memberships")
    op.drop_table("groups")
    op.drop_table("users")
    op.drop_table("backends")
    op.drop_table("site_zone_memberships")
    op.drop_table("zones")
    op.drop_table("sites")
