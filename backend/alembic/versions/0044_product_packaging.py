"""Conditionnements produits explicites (RC1, mission §5).

Additif et sans backfill : ``products.purchase_unit``,
``products.sale_unit``, ``products.units_per_package`` — tous nullable.
Aucune conversion n'est appliquée au stock à ce stade : les valeurs ne
sont posées que lorsque le commerçant les définit explicitement.

Revision ID: 0044_product_packaging
Revises: 0043_transactions_supplier_id
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0044_product_packaging"
down_revision: Union[str, Sequence[str], None] = "0043_transactions_supplier_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = (
    ("purchase_unit", sa.String(32)),
    ("sale_unit", sa.String(32)),
    ("units_per_package", sa.Numeric(12, 3)),
)


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    if not _has_table(table):
        return False
    return column in {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_table("products"):
        return
    for name, type_ in _COLUMNS:
        if not _has_column("products", name):
            op.add_column("products", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    if not _has_table("products"):
        return
    for name, _type in reversed(_COLUMNS):
        if _has_column("products", name):
            if op.get_bind().dialect.name == "sqlite":
                # Pas de FK/index sur ces colonnes : DROP COLUMN nu suffit,
                # mais la recopie batch reste le chemin sûr du dépôt.
                with op.batch_alter_table("products") as batch_op:
                    batch_op.drop_column(name)
            else:
                op.drop_column("products", name)
