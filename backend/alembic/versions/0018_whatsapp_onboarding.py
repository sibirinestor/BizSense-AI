"""Inscription autonome WhatsApp-first : sessions et liens d'accès.

Additif et réversible. Aucune table existante n'est modifiée et aucun compte
n'est créé ou rattaché par cette migration : les deux tables sont vides au
départ.

Aucun secret n'est stocké en clair : ``whatsapp_access_links.token_hash`` ne
contient que l'empreinte SHA-256 du lien.

Revision ID: 0018_whatsapp_onboarding
Revises: 0017_merchant_session_and_verification
Create Date: 2026-11-27 00:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0018_whatsapp_onboarding"
down_revision: Union[str, Sequence[str], None] = "0017_merchant_session_and_verification"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_index(inspector, table: str, index_name: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(ix["name"] == index_name for ix in inspector.get_indexes(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_table(inspector, "whatsapp_onboarding_sessions"):
        op.create_table(
            "whatsapp_onboarding_sessions",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("wa_id", sa.String(length=32), nullable=False),
            sa.Column("wa_id_e164", sa.String(length=32), nullable=True),
            sa.Column("phone_number_id", sa.String(length=64), nullable=True),
            sa.Column(
                "state",
                sa.String(length=32),
                nullable=False,
                server_default="awaiting_business_name",
            ),
            sa.Column("sender_name", sa.String(length=120), nullable=True),
            sa.Column("business_name", sa.String(length=160), nullable=True),
            sa.Column("sector", sa.String(length=64), nullable=True),
            sa.Column("city", sa.String(length=120), nullable=True),
            sa.Column("consent_version", sa.String(length=64), nullable=True),
            sa.Column("consent_requested_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("consent_accepted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("final_confirmed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "completed_user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "completed_business_id",
                sa.String(length=36),
                sa.ForeignKey("businesses.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("failure_reason", sa.String(length=64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            # Déclarée dans le CREATE TABLE : SQLite refuse l'ajout d'une
            # contrainte d'unicité après coup (ALTER non supporté).
            sa.UniqueConstraint(
                "wa_id", "phone_number_id", name="uq_whatsapp_onboarding_wa_phone"
            ),
        )

    inspector = sa.inspect(bind)
    if not _has_index(
        inspector, "whatsapp_onboarding_sessions", "ix_whatsapp_onboarding_sessions_wa_id"
    ):
        op.create_index(
            "ix_whatsapp_onboarding_sessions_wa_id",
            "whatsapp_onboarding_sessions",
            ["wa_id"],
        )
    inspector = sa.inspect(bind)
    if not _has_index(
        inspector, "whatsapp_onboarding_sessions", "ix_whatsapp_onboarding_state"
    ):
        op.create_index(
            "ix_whatsapp_onboarding_state", "whatsapp_onboarding_sessions", ["state"]
        )
    inspector = sa.inspect(bind)
    if not _has_index(
        inspector,
        "whatsapp_onboarding_sessions",
        "ix_whatsapp_onboarding_sessions_completed_user_id",
    ):
        op.create_index(
            "ix_whatsapp_onboarding_sessions_completed_user_id",
            "whatsapp_onboarding_sessions",
            ["completed_user_id"],
        )
    inspector = sa.inspect(bind)
    if not _has_index(
        inspector,
        "whatsapp_onboarding_sessions",
        "ix_whatsapp_onboarding_sessions_completed_business_id",
    ):
        op.create_index(
            "ix_whatsapp_onboarding_sessions_completed_business_id",
            "whatsapp_onboarding_sessions",
            ["completed_business_id"],
        )
    inspector = sa.inspect(bind)
    if not _has_table(inspector, "whatsapp_access_links"):
        op.create_table(
            "whatsapp_access_links",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "business_id",
                sa.String(length=36),
                sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column(
                "purpose", sa.String(length=32), nullable=False, server_default="first_login"
            ),
            sa.Column(
                "source",
                sa.String(length=32),
                nullable=False,
                server_default="whatsapp_onboarding",
            ),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("token_hash", name="uq_whatsapp_access_links_token_hash"),
        )

    inspector = sa.inspect(bind)
    if not _has_index(inspector, "whatsapp_access_links", "ix_whatsapp_access_links_user_id"):
        op.create_index("ix_whatsapp_access_links_user_id", "whatsapp_access_links", ["user_id"])
    inspector = sa.inspect(bind)
    if not _has_index(
        inspector, "whatsapp_access_links", "ix_whatsapp_access_links_business_id"
    ):
        op.create_index(
            "ix_whatsapp_access_links_business_id", "whatsapp_access_links", ["business_id"]
        )
    # Aucun index séparé sur token_hash : la contrainte UNIQUE en crée déjà un.
    # En SQL, NULL n'étant jamais égal à NULL, l'unicité (wa_id, phone_number_id)
    # n'empêche pas deux sessions sans phone_number_id. L'index partiel ci-dessous
    # ferme cette brèche sur SQLite comme sur PostgreSQL.
    inspector = sa.inspect(bind)
    if not _has_index(
        inspector,
        "whatsapp_onboarding_sessions",
        "uq_whatsapp_onboarding_wa_without_phone_number_id",
    ):
        op.create_index(
            "uq_whatsapp_onboarding_wa_without_phone_number_id",
            "whatsapp_onboarding_sessions",
            ["wa_id"],
            unique=True,
            sqlite_where=sa.text("phone_number_id IS NULL"),
            postgresql_where=sa.text("phone_number_id IS NULL"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, "whatsapp_access_links"):
        op.drop_table("whatsapp_access_links")
    inspector = sa.inspect(bind)
    if _has_table(inspector, "whatsapp_onboarding_sessions"):
        op.drop_table("whatsapp_onboarding_sessions")
