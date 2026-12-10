"""Super Admin: plans, abonnements entreprise, annonces plateforme.

Additive : crée trois tables vides. Aucune donnée existante n'est modifiée.
Réversible : downgrade supprime les tables créées.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0040_superadmin"
down_revision: Union[str, Sequence[str], None] = "0039_ai_pricing_units"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("subscription_plans"):
        op.create_table(
            "subscription_plans",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("code", sa.String(64), nullable=False, unique=True),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("price_xof", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("period", sa.String(16), nullable=False, server_default="monthly"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("limits_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("features_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("trial_days", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_by_user_id", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_subscription_plans_code", "subscription_plans", ["code"])
    if not _has_table("business_subscriptions"):
        op.create_table(
            "business_subscriptions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("business_id", sa.String(36), nullable=False),
            sa.Column("plan_id", sa.String(36), nullable=True),
            sa.Column("plan_code", sa.String(64), nullable=False, server_default=""),
            sa.Column("status", sa.String(16), nullable=False, server_default="trial"),
            sa.Column("source", sa.String(16), nullable=False, server_default="manual"),
            sa.Column("plan_snapshot_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
            sa.Column("amount_xof", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("assigned_by_user_id", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_business_subscriptions_business", "business_subscriptions", ["business_id"])
        op.create_index("ix_business_subscriptions_status", "business_subscriptions", ["status"])
    if not _has_table("platform_announcements"):
        op.create_table(
            "platform_announcements",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("kind", sa.String(16), nullable=False, server_default="info"),
            sa.Column("target", sa.String(64), nullable=False, server_default="all"),
            sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
            sa.Column("created_by_user_id", sa.String(36), nullable=True),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_platform_announcements_status", "platform_announcements", ["status"])


def downgrade() -> None:
    for name in ("platform_announcements", "business_subscriptions", "subscription_plans"):
        if _has_table(name):
            op.drop_table(name)
