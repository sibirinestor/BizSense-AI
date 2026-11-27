"""P0-A daily account closes.

Revision ID: 0007_p0_daily_closes
Revises: 0006_p0_receivable_sale_link
Create Date: 2026-11-23 00:00:06
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_p0_daily_closes"
down_revision: Union[str, Sequence[str], None] = "0006_p0_receivable_sale_link"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if _has_table(inspector, "daily_account_closes"):
        return

    op.create_table(
        "daily_account_closes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column("account_id", sa.String(length=36), nullable=False),
        sa.Column("declaration_id", sa.String(length=36), nullable=True),
        sa.Column("close_date", sa.Date(), nullable=False),
        sa.Column("theoretical_balance", sa.Integer(), nullable=False),
        sa.Column("declared_balance", sa.Integer(), nullable=False),
        sa.Column("difference", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="XOF"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="closed"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("closed_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("declared_balance >= 0", name="ck_daily_close_declared_non_negative"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["financial_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["declaration_id"], ["account_balance_declarations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["closed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "business_id", "account_id", "close_date", name="uq_daily_close_business_account_date"
        ),
        sa.UniqueConstraint(
            "business_id", "idempotency_key", name="uq_daily_close_business_idempotency"
        ),
    )
    op.create_index("ix_daily_account_closes_business_id", "daily_account_closes", ["business_id"])
    op.create_index("ix_daily_account_closes_account_id", "daily_account_closes", ["account_id"])
    op.create_index("ix_daily_account_closes_declaration_id", "daily_account_closes", ["declaration_id"])
    op.create_index("ix_daily_account_closes_close_date", "daily_account_closes", ["close_date"])
    op.create_index(
        "ix_daily_account_closes_closed_by_user_id", "daily_account_closes", ["closed_by_user_id"]
    )


def downgrade() -> None:
    # Conservative by design: closes are immutable accounting evidence.
    pass
