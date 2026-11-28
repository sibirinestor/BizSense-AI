"""WhatsApp: webhook idempotency events after secure account linking.

Revision ID: 0010_whatsapp_webhook_events
Revises: 0009_wa_link_codes
Create Date: 2026-11-25 00:00:09
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0010_whatsapp_webhook_events"
down_revision: Union[str, Sequence[str], None] = "0009_wa_link_codes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # La table de liaison est déjà créée par 0009_wa_link_codes. Cette révision
    # ajoute uniquement la table d'idempotence des webhooks si une base ancienne
    # ne la possède pas encore.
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


def downgrade() -> None:
    # Les événements de webhook sont une trace d'idempotence : on ne les
    # supprime pas lors d'un downgrade.
    pass
