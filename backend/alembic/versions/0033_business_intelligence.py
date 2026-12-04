"""Copilote de gestion : notifications, préférences et bilans.

Revision ID: 0033_business_intelligence
Revises: 0032_ai_budget_reservations
Create Date: 2026-12-04
"""

from alembic import op
import sqlalchemy as sa

revision = "0033_business_intelligence"
down_revision = "0032_ai_budget_reservations"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("business_notification_preferences"):
        op.create_table(
            "business_notification_preferences",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("business_id", sa.String(length=36), nullable=False),
            sa.Column("enabled_categories_json", sa.Text(), nullable=False),
            sa.Column("channels_json", sa.Text(), nullable=False),
            sa.Column("quiet_hours_start", sa.String(length=5), nullable=True),
            sa.Column("quiet_hours_end", sa.String(length=5), nullable=True),
            sa.Column("daily_report_enabled", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("daily_report_time", sa.String(length=5), nullable=False, server_default="20:00"),
            sa.Column("weekly_report_enabled", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("weekly_report_time", sa.String(length=5), nullable=False, server_default="19:00"),
            sa.Column("monthly_report_enabled", sa.Boolean(), nullable=False, server_default="1"),
            sa.Column("monthly_report_time", sa.String(length=5), nullable=False, server_default="19:00"),
            sa.Column("paused_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("business_id", name="uq_notification_preferences_business"),
        )
        op.create_index(
            "ix_notification_preferences_business",
            "business_notification_preferences",
            ["business_id"],
        )

    if not _has_table("business_notifications"):
        op.create_table(
            "business_notifications",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("business_id", sa.String(length=36), nullable=False),
            sa.Column("category", sa.String(length=32), nullable=False),
            sa.Column("priority", sa.String(length=16), nullable=False, server_default="normal"),
            sa.Column("title", sa.String(length=160), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("data_json", sa.Text(), nullable=False),
            sa.Column("dedup_key", sa.String(length=255), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="unread"),
            sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("business_id", "dedup_key", name="uq_notification_business_dedup"),
        )
        op.create_index("ix_notifications_business_created", "business_notifications", ["business_id", "created_at"])
        op.create_index("ix_notifications_business_status", "business_notifications", ["business_id", "status"])
        op.create_index("ix_notifications_category", "business_notifications", ["category"])

    if not _has_table("notification_deliveries"):
        op.create_table(
            "notification_deliveries",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("business_id", sa.String(length=36), nullable=False),
            sa.Column("notification_id", sa.String(length=36), nullable=False),
            sa.Column("channel", sa.String(length=32), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="delivered"),
            sa.Column("error_code", sa.String(length=64), nullable=True),
            sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(
                ["notification_id"], ["business_notifications.id"], ondelete="CASCADE"
            ),
            sa.UniqueConstraint(
                "notification_id", "channel", name="uq_notification_delivery_channel"
            ),
        )
        op.create_index(
            "ix_notification_deliveries_business",
            "notification_deliveries",
            ["business_id", "attempted_at"],
        )

    if not _has_table("business_reports"):
        op.create_table(
            "business_reports",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("business_id", sa.String(length=36), nullable=False),
            sa.Column("report_type", sa.String(length=16), nullable=False),
            sa.Column("period_start", sa.Date(), nullable=False),
            sa.Column("period_end", sa.Date(), nullable=False),
            sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("payload_json", sa.Text(), nullable=False),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="generated"),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.UniqueConstraint(
                "business_id", "report_type", "period_start", name="uq_report_business_type_period"
            ),
        )
        op.create_index(
            "ix_business_reports_business_generated",
            "business_reports",
            ["business_id", "generated_at"],
        )
        op.create_index("ix_business_reports_type", "business_reports", ["report_type"])


def downgrade() -> None:
    for table in (
        "business_reports",
        "notification_deliveries",
        "business_notifications",
        "business_notification_preferences",
    ):
        if _has_table(table):
            op.drop_table(table)
