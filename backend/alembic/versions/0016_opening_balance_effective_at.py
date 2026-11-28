"""Date d'effet explicite du solde initial des comptes financiers.

Additif et rétrocompatible : la colonne est nullable et aucun solde existant
n'est réécrit. ``NULL`` conserve le comportement historique (solde initial
valable sur tout l'historique) ; les nouveaux comptes reçoivent une date
d'effet explicite au moment de leur création.

Aucun backfill n'est effectué : modifier la date d'effet de comptes existants
changerait leurs bilans historiques.

Revision ID: 0016_opening_balance_effective_at
Revises: 0015_sector_and_sale_idempotency
Create Date: 2026-11-27 00:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0016_opening_balance_effective_at"
down_revision: Union[str, Sequence[str], None] = "0015_sector_and_sale_idempotency"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_column(inspector, table: str, column: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(c["name"] == column for c in inspector.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _has_column(
        inspector, "financial_accounts", "opening_balance_effective_at"
    ):
        op.add_column(
            "financial_accounts",
            sa.Column(
                "opening_balance_effective_at",
                sa.DateTime(timezone=True),
                nullable=True,
            ),
        )
    # Pas de UPDATE : les lignes existantes restent à NULL.


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_column(inspector, "financial_accounts", "opening_balance_effective_at"):
        with op.batch_alter_table("financial_accounts") as batch_op:
            batch_op.drop_column("opening_balance_effective_at")
