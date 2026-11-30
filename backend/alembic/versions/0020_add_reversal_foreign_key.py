"""PG-01 — clé étrangère self-référencielle sur transactions.reversal_of_id.

La migration 0019 a ajouté la colonne et son index unique, mais pas la
contrainte déclarée dans le modèle ORM. Cette migration additive aligne le
schéma Alembic sur le modèle, sans réécrire aucune donnée.

Revision ID: 0020_add_reversal_foreign_key
Revises: 0019_financial_corrections_and_reversals
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0020_add_reversal_foreign_key"
down_revision: Union[str, Sequence[str], None] = "0019_financial_corrections_and_reversals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONSTRAINT_NAME = "fk_transactions_reversal_of"


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_column(inspector, table: str, column: str) -> bool:
    return _has_table(inspector, table) and column in {
        c["name"] for c in inspector.get_columns(table)
    }


def _has_reversal_fk(inspector) -> bool:
    if not _has_table(inspector, "transactions"):
        return False
    for fk in inspector.get_foreign_keys("transactions"):
        if fk.get("referred_table") == "transactions" and fk.get("constrained_columns") == [
            "reversal_of_id"
        ]:
            return True
    return False


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _has_column(inspector, "transactions", "reversal_of_id"):
        return
    if _has_reversal_fk(inspector):
        return
    if bind.dialect.name == "sqlite":
        # SQLite ne sait pas ajouter une contrainte après coup et la recopie
        # batch échoue sur les contraintes historiques sans nom. Le schéma
        # SQLite de test est créé via Base.metadata (où la FK est déclarée) ;
        # la cible de production PostgreSQL reçoit bien la contrainte ici.
        return
    op.create_foreign_key(
        CONSTRAINT_NAME,
        "transactions",
        "transactions",
        ["reversal_of_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _has_table(inspector, "transactions"):
        return
    if bind.dialect.name == "sqlite":
        return
    names = {fk.get("name") for fk in inspector.get_foreign_keys("transactions")}
    if CONSTRAINT_NAME in names:
        op.drop_constraint(CONSTRAINT_NAME, "transactions", type_="foreignkey")
