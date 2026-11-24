"""Task 7 - sales and sale lines.

Revision ID: 0003_task7_sales_and_sale_lines
Revises: 0002_task6_catalog_categories_products
Create Date: 2026-11-23 00:00:02

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0003_task7_sales_and_sale_lines"
down_revision: Union[str, Sequence[str], None] = "0002_task6_catalog_categories_products"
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

    if not _has_table(inspector, "sales"):
        op.create_table(
            "sales",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("business_id", sa.String(length=36), nullable=False),
            sa.Column("customer_id", sa.String(length=36), nullable=True),
            sa.Column("sale_number", sa.String(length=64), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="pending_confirmation"),
            sa.Column("sale_date", sa.DateTime(timezone=True), nullable=False),
            sa.Column("subtotal", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("discount_total", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_amount", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("amount_paid", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("amount_due", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("currency", sa.String(length=8), nullable=False, server_default="XOF"),
            sa.Column("payment_method", sa.String(length=32), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("source_channel", sa.String(length=32), nullable=False, server_default="api"),
            sa.Column("source_message_id", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("subtotal >= 0", name="ck_sales_subtotal_non_negative"),
            sa.CheckConstraint("discount_total >= 0", name="ck_sales_discount_non_negative"),
            sa.CheckConstraint("total_amount >= 0", name="ck_sales_total_non_negative"),
            sa.CheckConstraint("amount_paid >= 0", name="ck_sales_amount_paid_non_negative"),
            sa.CheckConstraint("amount_due >= 0", name="ck_sales_amount_due_non_negative"),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["source_message_id"], ["messages.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_sales_business_id", "sales", ["business_id"], unique=False)
        op.create_index("ix_sales_customer_id", "sales", ["customer_id"], unique=False)
        op.create_index("ix_sales_sale_number", "sales", ["sale_number"], unique=False)
        op.create_index("ix_sales_status", "sales", ["status"], unique=False)
        op.create_index("ix_sales_sale_date", "sales", ["sale_date"], unique=False)
        op.create_index("ix_sales_source_message_id", "sales", ["source_message_id"], unique=False)

    inspector = sa.inspect(bind)
    if not _has_table(inspector, "sale_lines"):
        op.create_table(
            "sale_lines",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("business_id", sa.String(length=36), nullable=False),
            sa.Column("sale_id", sa.String(length=36), nullable=False),
            sa.Column("product_id", sa.String(length=36), nullable=True),
            sa.Column("description", sa.String(length=255), nullable=False),
            sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
            sa.Column("unit", sa.String(length=32), nullable=False, server_default="pièce"),
            sa.Column("unit_price", sa.Integer(), nullable=False),
            sa.Column("line_total", sa.Integer(), nullable=False),
            sa.Column("cost_price_snapshot", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("quantity > 0", name="ck_sale_lines_quantity_positive"),
            sa.CheckConstraint("unit_price >= 0", name="ck_sale_lines_unit_price_non_negative"),
            sa.CheckConstraint("line_total >= 0", name="ck_sale_lines_line_total_non_negative"),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_sale_lines_business_id", "sale_lines", ["business_id"], unique=False)
        op.create_index("ix_sale_lines_sale_id", "sale_lines", ["sale_id"], unique=False)
        op.create_index("ix_sale_lines_product_id", "sale_lines", ["product_id"], unique=False)

    inspector = sa.inspect(bind)
    if _has_table(inspector, "transactions") and not _has_column(inspector, "transactions", "sale_id"):
        with op.batch_alter_table("transactions") as batch_op:
            batch_op.add_column(sa.Column("sale_id", sa.String(length=36), nullable=True))
            batch_op.create_foreign_key("fk_transactions_sale_id", "sales", ["sale_id"], ["id"], ondelete="SET NULL")
            batch_op.create_index("ix_transactions_sale_id", ["sale_id"], unique=False)

    inspector = sa.inspect(bind)
    if _has_table(inspector, "transactions") and _has_column(inspector, "transactions", "sale_id"):
        if not _has_index(inspector, "transactions", "ix_transactions_sale_id"):
            try:
                op.create_index("ix_transactions_sale_id", "transactions", ["sale_id"], unique=False)
            except Exception:
                pass


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, "transactions") and _has_column(inspector, "transactions", "sale_id"):
        with op.batch_alter_table("transactions") as batch_op:
            try:
                batch_op.drop_index("ix_transactions_sale_id")
            except Exception:
                pass
            # PostgreSQL supprime automatiquement la FK avec la colonne ; un
            # drop_constraint explicite ferait échouer le rollback.
            batch_op.drop_column("sale_id")

    inspector = sa.inspect(bind)
    if _has_table(inspector, "sale_lines"):
        op.drop_index("ix_sale_lines_product_id", table_name="sale_lines")
        op.drop_index("ix_sale_lines_sale_id", table_name="sale_lines")
        op.drop_index("ix_sale_lines_business_id", table_name="sale_lines")
        op.drop_table("sale_lines")
    inspector = sa.inspect(bind)
    if _has_table(inspector, "sales"):
        op.drop_index("ix_sales_source_message_id", table_name="sales")
        op.drop_index("ix_sales_sale_date", table_name="sales")
        op.drop_index("ix_sales_status", table_name="sales")
        op.drop_index("ix_sales_sale_number", table_name="sales")
        op.drop_index("ix_sales_customer_id", table_name="sales")
        op.drop_index("ix_sales_business_id", table_name="sales")
        op.drop_table("sales")
