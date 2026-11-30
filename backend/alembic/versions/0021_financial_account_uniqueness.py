"""Unique financial account per (business, account_type).

Empêche qu'un commerce se retrouve avec plusieurs comptes du même type
(cash / mobile_money) lorsque deux créations sont exécutées simultanément.

Additive et non destructive : la contrainte n'est créée que si aucune donnée
existante ne la viole. Si des doublons historiques subsistent, la migration
n'échoue pas et laisse le contrôle applicatif (verrouillage + relecture)
assurer l'unicité ; les doublons sont signalés dans les logs de migration.

Revision ID: 0021_financial_account_uniqueness
Revises: 0020_add_reversal_foreign_key
"""

from __future__ import annotations

import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0021_financial_account_uniqueness"
down_revision: Union[str, Sequence[str], None] = "0020_add_reversal_foreign_key"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONSTRAINT_NAME = "uq_financial_account_business_type"

logger = logging.getLogger("alembic.runtime.migration")


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_constraint(inspector) -> bool:
    if not _has_table(inspector, "financial_accounts"):
        return False
    return any(
        uq.get("name") == CONSTRAINT_NAME
        for uq in inspector.get_unique_constraints("financial_accounts")
    )


def _has_index(inspector) -> bool:
    if not _has_table(inspector, "financial_accounts"):
        return False
    return any(
        ix.get("name") == CONSTRAINT_NAME
        for ix in inspector.get_indexes("financial_accounts")
    )


def _has_columns(inspector, table: str, columns: set[str]) -> bool:
    if not _has_table(inspector, table):
        return False
    existing = {c["name"] for c in inspector.get_columns(table)}
    return columns.issubset(existing)


def _duplicate_groups(bind) -> list[tuple[str, str, int]]:
    rows = bind.execute(
        sa.text(
            "SELECT business_id, account_type, COUNT(*) AS c "
            "FROM financial_accounts "
            "GROUP BY business_id, account_type "
            "HAVING COUNT(*) > 1"
        )
    ).mappings().all()
    return [(r["business_id"], r["account_type"], r["c"]) for r in rows]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _has_table(inspector, "financial_accounts"):
        return
    if _has_constraint(inspector) or _has_index(inspector):
        return

    # Les schémas historiques reconstruits par certains tests peuvent ne pas
    # encore contenir ces colonnes : la contrainte n'a alors pas de sens.
    if not _has_columns(inspector, "financial_accounts", {"business_id", "account_type"}):
        return

    duplicates = _duplicate_groups(bind)
    if duplicates:
        # Aucune fusion ni suppression automatique de comptes financiers :
        # on n'invalide pas l'historique existant. L'unicité reste garantie
        # côté application, et ces groupes doivent être résolus manuellement.
        for business_id, account_type, count in duplicates:
            logger.warning(
                "financial_accounts: %s comptes %s pour le commerce %s — "
                "contrainte unique non créée",
                count,
                account_type,
                business_id,
            )
        return

    if bind.dialect.name == "sqlite":
        # SQLite ne sait pas ajouter une contrainte après coup ; le schéma de
        # test est créé via Base.metadata où la contrainte est déclarée.
        return

    op.create_unique_constraint(
        CONSTRAINT_NAME, "financial_accounts", ["business_id", "account_type"]
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _has_table(inspector, "financial_accounts"):
        return
    if bind.dialect.name == "sqlite":
        return
    if _has_constraint(inspector):
        op.drop_constraint(CONSTRAINT_NAME, "financial_accounts", type_="unique")
