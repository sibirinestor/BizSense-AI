"""Ajout du lien photo sur les produits du catalogue.

Revision ID: 0037_product_image_url
Revises: 0036_pending_confirmation_updated_at
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0037_product_image_url"
down_revision: Union[str, Sequence[str], None] = "0036_pending_confirmation_updated_at"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    if not _has_table(table):
        return False
    return column in {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_table("products"):
        return
    if _has_column("products", "image_url"):
        return
    with op.batch_alter_table("products") as batch_op:
        batch_op.add_column(sa.Column("image_url", sa.String(length=1024), nullable=True))


def downgrade() -> None:
    if not _has_table("products"):
        return
    if not _has_column("products", "image_url"):
        return
    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_column("image_url")
