"""WhatsApp: webhook claims and single-use account linking codes.

Revision ID: 0009_whatsapp_linking
Revises: 0008_p0_ai_analyses
Create Date: 2026-11-25 00:00:09
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009_whatsapp_linking"
down_revision: Union[str, Sequence[str], None] = "0008_p0_ai_analyses"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Une base neuve crée déjà toutes les tables depuis les métadonnées (0001).
    tables = sa.inspect(op.get_bind()).get_table_names()

    if "webhook_events" not in tables:
        op.create_table(
            "webhook_events",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("idempotency_key", sa.String(length=255), nullable=False),
            sa.Column("event_type", sa.String(length=64), nullable=True),
            sa.Column("payload", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("provider", "idempotency_key", name="uq_webhook_provider_key"),
        )

    if "whatsapp_link_codes" not in tables:
        op.create_table(
            "whatsapp_link_codes",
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
            sa.Column("code_hash", sa.String(length=64), nullable=False, unique=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_whatsapp_link_codes_user_id", "whatsapp_link_codes", ["user_id"])
        op.create_index(
            "ix_whatsapp_link_codes_business_id", "whatsapp_link_codes", ["business_id"]
        )


def downgrade() -> None:
    if "whatsapp_link_codes" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("whatsapp_link_codes")
