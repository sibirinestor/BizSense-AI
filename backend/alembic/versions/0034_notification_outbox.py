"""Outbox multicanale pour les notifications.

Revision ID: 0034_notification_outbox
Revises: 0033_business_intelligence
Create Date: 2026-12-04
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0034_notification_outbox"
down_revision: Union[str, Sequence[str], None] = "0033_business_intelligence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    if not _has_table(table):
        return False
    return any(col["name"] == column for col in sa.inspect(op.get_bind()).get_columns(table))


def upgrade() -> None:
    if not _has_table("business_notification_preferences"):
        return

    if not _has_column("business_notification_preferences", "whatsapp_consent"):
        op.add_column(
            "business_notification_preferences",
            sa.Column("whatsapp_consent", sa.Boolean(), nullable=False, server_default="0"),
        )
    if not _has_column("business_notification_preferences", "whatsapp_consent_at"):
        op.add_column(
            "business_notification_preferences",
            sa.Column("whatsapp_consent_at", sa.DateTime(timezone=True), nullable=True),
        )

    if not _has_table("notification_deliveries"):
        return

    if not _has_column("notification_deliveries", "error_detail"):
        op.add_column("notification_deliveries", sa.Column("error_detail", sa.Text(), nullable=True))
    if not _has_column("notification_deliveries", "attempt_count"):
        op.add_column(
            "notification_deliveries",
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        )
    if not _has_column("notification_deliveries", "max_attempts"):
        op.add_column(
            "notification_deliveries",
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        )
    if not _has_column("notification_deliveries", "next_attempt_at"):
        op.add_column(
            "notification_deliveries",
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        )
    if not _has_column("notification_deliveries", "external_message_id"):
        op.add_column(
            "notification_deliveries",
            sa.Column("external_message_id", sa.String(length=128), nullable=True),
        )
    if not _has_column("notification_deliveries", "provider"):
        op.add_column(
            "notification_deliveries",
            sa.Column("provider", sa.String(length=32), nullable=True),
        )
    if not _has_column("notification_deliveries", "started_at"):
        op.add_column(
            "notification_deliveries",
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        )
    if not _has_column("notification_deliveries", "completed_at"):
        op.add_column(
            "notification_deliveries",
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        )

    # Index pour le polling du worker (création idempotente, compatible PostgreSQL).
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("notification_deliveries")}
    if "ix_notification_deliveries_status_next" not in existing_indexes:
        op.create_index(
            "ix_notification_deliveries_status_next",
            "notification_deliveries",
            ["status", "next_attempt_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("notification_deliveries")}
    if "ix_notification_deliveries_status_next" in existing_indexes:
        op.drop_index("ix_notification_deliveries_status_next", table_name="notification_deliveries")
    for col in (
        "completed_at",
        "started_at",
        "provider",
        "external_message_id",
        "next_attempt_at",
        "max_attempts",
        "attempt_count",
        "error_detail",
    ):
        if _has_column("notification_deliveries", col):
            op.drop_column("notification_deliveries", col)
    for col in ("whatsapp_consent_at", "whatsapp_consent"):
        if _has_column("business_notification_preferences", col):
            op.drop_column("business_notification_preferences", col)
