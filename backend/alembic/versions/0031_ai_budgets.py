"""Budgets financiers mensuels pour les appels IA.

Additive et réversible. La table ``ai_budgets`` complète les quotas d'appels
existants sans modifier ``ai_quotas`` ni ``ai_usage_records``.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0031_ai_budgets"
down_revision: Union[str, Sequence[str], None] = "0030_otp_hardening"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("ai_budgets"):
        # Table déjà créée par le socle initial (0001) sur une base fraîche.
        # On s'assure seulement que l'index existe.
        if not any(ix.get("name") == "ix_ai_budgets_scope_period" for ix in inspector.get_indexes("ai_budgets")):
            op.create_index("ix_ai_budgets_scope_period", "ai_budgets", ["scope_type", "merchant_id", "feature", "period_start"])
        return
    op.create_table(
        "ai_budgets",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("scope_type", sa.String(length=16), nullable=False, server_default="global"),
        sa.Column("merchant_id", sa.String(length=36), nullable=True),
        sa.Column("feature", sa.String(length=64), nullable=True),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_timezone", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("limit_amount", sa.Numeric(20, 8), nullable=True),
        sa.Column("consumed_amount", sa.Numeric(20, 8), nullable=False, server_default="0"),
        sa.Column("reserved_amount", sa.Numeric(20, 8), nullable=False, server_default="0"),
        sa.Column("warning_threshold_percent", sa.Integer(), nullable=False, server_default="70"),
        sa.Column("critical_threshold_percent", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("block_on_exceed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "scope_type",
            "merchant_id",
            "feature",
            "period_start",
            name="uq_ai_budgets_scope_period",
        ),
    )
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not any(ix.get("name") == "ix_ai_budgets_scope_period" for ix in inspector.get_indexes("ai_budgets")):
        op.create_index("ix_ai_budgets_scope_period", "ai_budgets", ["scope_type", "merchant_id", "feature", "period_start"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("ai_budgets"):
        return
    if any(ix.get("name") == "ix_ai_budgets_scope_period" for ix in inspector.get_indexes("ai_budgets")):
        op.drop_index("ix_ai_budgets_scope_period", table_name="ai_budgets")
    op.drop_table("ai_budgets")
