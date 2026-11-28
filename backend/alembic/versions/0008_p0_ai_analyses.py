"""P0-B AI financial analyses.

Revision ID: 0008_p0_ai_analyses
Revises: 0007_p0_daily_closes
Create Date: 2026-11-23 00:00:08
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_p0_ai_analyses"
down_revision: Union[str, Sequence[str], None] = "0007_p0_daily_closes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if _has_table(inspector, "ai_financial_analyses"):
        return

    op.create_table(
        "ai_financial_analyses",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column(
            "analysis_type",
            sa.String(length=64),
            nullable=False,
            server_default="reconciliation_explanation",
        ),
        sa.Column("close_id", sa.String(length=36), nullable=False),
        sa.Column("account_id", sa.String(length=36), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="processing"),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("snapshot_json", sa.Text(), nullable=False),
        sa.Column("result_json", sa.Text(), nullable=True),
        sa.Column("confidence", sa.String(length=16), nullable=True),
        sa.Column("confidence_score", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["close_id"], ["daily_account_closes.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["financial_accounts.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "business_id",
            "idempotency_key",
            name="uq_ai_analysis_business_idempotency",
        ),
    )
    op.create_index(
        "ix_ai_financial_analyses_business_created",
        "ai_financial_analyses",
        ["business_id", "created_at"],
    )
    op.create_index("ix_ai_financial_analyses_close_id", "ai_financial_analyses", ["close_id"])
    op.create_index("ix_ai_financial_analyses_business_id", "ai_financial_analyses", ["business_id"])
    op.create_index("ix_ai_financial_analyses_account_id", "ai_financial_analyses", ["account_id"])
    op.create_index("ix_ai_financial_analyses_status", "ai_financial_analyses", ["status"])
    op.create_index(
        "ix_ai_financial_analyses_created_by_user_id",
        "ai_financial_analyses",
        ["created_by_user_id"],
    )


def downgrade() -> None:
    # Conservative by design: analyses are audit/accounting evidence.
    pass
