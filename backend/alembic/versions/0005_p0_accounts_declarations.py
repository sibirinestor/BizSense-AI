"""P0-A accounts and balance declarations.

Revision ID: 0005_p0_accounts_declarations
Revises: 0004_p0_foundations
Create Date: 2026-11-23 00:00:04
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005_p0_accounts_declarations"
down_revision: Union[str, Sequence[str], None] = "0004_p0_foundations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if _has_table(inspector, "account_balance_declarations"):
        return

    op.create_table(
        "account_balance_declarations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column("account_id", sa.String(length=36), nullable=False),
        sa.Column("declared_balance", sa.Integer(), nullable=False),
        sa.Column("theoretical_balance", sa.Integer(), nullable=False),
        sa.Column("difference", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="XOF"),
        sa.Column("declared_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="api"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("declared_balance >= 0", name="ck_balance_declaration_non_negative"),
        sa.CheckConstraint("theoretical_balance IS NOT NULL", name="ck_balance_declaration_theoretical_present"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["financial_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "business_id", "idempotency_key", name="uq_balance_declaration_business_idempotency"
        ),
    )
    op.create_index(
        "ix_account_balance_declarations_business_id",
        "account_balance_declarations",
        ["business_id"],
        unique=False,
    )
    op.create_index(
        "ix_account_balance_declarations_account_id",
        "account_balance_declarations",
        ["account_id"],
        unique=False,
    )
    op.create_index(
        "ix_account_balance_declarations_created_by_user_id",
        "account_balance_declarations",
        ["created_by_user_id"],
        unique=False,
    )


def downgrade() -> None:
    # Conservative by design: declarations are accounting evidence.
    pass
