"""Task 6 - minimal catalog: categories and products.

Revision ID: 0002_task6_catalog_categories_products
Revises: 0001_task1_task2_schema
Create Date: 2026-11-23 00:00:01

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0002_task6_catalog_categories_products"
down_revision: Union[str, Sequence[str], None] = "0001_task1_task2_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_table(inspector, "categories"):
        op.create_table(
            "categories",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("business_id", sa.String(length=36), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_categories_business_id", "categories", ["business_id"], unique=False)

    inspector = sa.inspect(bind)
    if not _has_table(inspector, "products"):
        op.create_table(
            "products",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("business_id", sa.String(length=36), nullable=False),
            sa.Column("category_id", sa.String(length=36), nullable=True),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("normalized_name", sa.String(length=160), nullable=False),
            sa.Column("unit", sa.String(length=32), nullable=False, server_default="pièce"),
            sa.Column("purchase_price", sa.Integer(), nullable=True),
            sa.Column("sale_price", sa.Integer(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["category_id"], ["categories.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_products_business_id", "products", ["business_id"], unique=False)
        op.create_index("ix_products_category_id", "products", ["category_id"], unique=False)
        op.create_index("ix_products_normalized_name", "products", ["normalized_name"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, "products"):
        op.drop_index("ix_products_normalized_name", table_name="products")
        op.drop_index("ix_products_category_id", table_name="products")
        op.drop_index("ix_products_business_id", table_name="products")
        op.drop_table("products")
    inspector = sa.inspect(bind)
    if _has_table(inspector, "categories"):
        op.drop_index("ix_categories_business_id", table_name="categories")
        op.drop_table("categories")
