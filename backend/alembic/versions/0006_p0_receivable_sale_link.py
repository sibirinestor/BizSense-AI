"""P0-A: link receivables to sales and store credit due date.

Revision ID: 0006_p0_receivable_sale_link
Revises: 0005_p0_accounts_declarations
Create Date: 2026-11-23 00:00:05
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_p0_receivable_sale_link"
down_revision: Union[str, Sequence[str], None] = "0005_p0_accounts_declarations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_column(inspector, table: str, column: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(c["name"] == column for c in inspector.get_columns(table))


def _has_index(inspector, table: str, index_name: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(ix["name"] == index_name for ix in inspector.get_indexes(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _has_table(inspector, "sales") and not _has_column(inspector, "sales", "due_date"):
        with op.batch_alter_table("sales") as batch_op:
            batch_op.add_column(sa.Column("due_date", sa.DateTime(timezone=True), nullable=True))

    inspector = sa.inspect(bind)
    if _has_table(inspector, "customer_receivables") and not _has_column(
        inspector, "customer_receivables", "sale_id"
    ):
        with op.batch_alter_table("customer_receivables") as batch_op:
            batch_op.add_column(sa.Column("sale_id", sa.String(length=36), nullable=True))
            batch_op.create_foreign_key(
                "fk_customer_receivables_sale_id",
                "sales",
                ["sale_id"],
                ["id"],
                ondelete="SET NULL",
            )
            batch_op.create_index("ix_customer_receivables_sale_id", ["sale_id"], unique=False)

    inspector = sa.inspect(bind)
    if (
        _has_table(inspector, "customer_receivables")
        and _has_column(inspector, "customer_receivables", "sale_id")
        and not _has_index(inspector, "customer_receivables", "ix_customer_receivables_sale_id")
    ):
        try:
            op.create_index(
                "ix_customer_receivables_sale_id",
                "customer_receivables",
                ["sale_id"],
                unique=False,
            )
        except Exception:
            pass


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _has_table(inspector, "customer_receivables") and _has_column(
        inspector, "customer_receivables", "sale_id"
    ):
        with op.batch_alter_table("customer_receivables") as batch_op:
            try:
                batch_op.drop_index("ix_customer_receivables_sale_id")
            except Exception:
                pass
            # La FK est supprimée avec la colonne (comportement PostgreSQL).
            batch_op.drop_column("sale_id")

    inspector = sa.inspect(bind)
    if _has_table(inspector, "sales") and _has_column(inspector, "sales", "due_date"):
        with op.batch_alter_table("sales") as batch_op:
            batch_op.drop_column("due_date")
