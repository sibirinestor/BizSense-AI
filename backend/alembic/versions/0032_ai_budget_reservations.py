"""Réservations idempotentes des budgets IA.

Revision ID: 0032_ai_budget_reservations
Revises: 0031_ai_budgets
Create Date: 2026-12-03
"""

from alembic import op
import sqlalchemy as sa

revision = "0032_ai_budget_reservations"
down_revision = "0031_ai_budgets"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return inspector.has_table(name)


def upgrade() -> None:
    if _has_table("ai_budget_reservations"):
        return
    op.create_table(
        "ai_budget_reservations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("budget_id", sa.String(length=36), nullable=True),
        sa.Column("scope_type", sa.String(length=16), nullable=False, server_default="global"),
        sa.Column("merchant_id", sa.String(length=36), nullable=True),
        sa.Column("feature", sa.String(length=64), nullable=True),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("amount_reserved", sa.Numeric(20, 8), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="reserved"),
        sa.Column("consumed_amount", sa.Numeric(20, 8), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("regularized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expired_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_ai_budget_reservations_budget_status",
        "ai_budget_reservations",
        ["budget_id", "status"],
    )
    op.create_index(
        "ix_ai_budget_reservations_created",
        "ai_budget_reservations",
        ["created_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("ai_budget_reservations"):
        return
    for ix in ("ix_ai_budget_reservations_created", "ix_ai_budget_reservations_budget_status"):
        if any(i.get("name") == ix for i in inspector.get_indexes("ai_budget_reservations")):
            op.drop_index(ix, table_name="ai_budget_reservations")
    op.drop_table("ai_budget_reservations")
