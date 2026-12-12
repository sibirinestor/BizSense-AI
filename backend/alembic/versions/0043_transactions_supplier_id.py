"""Lien fournisseur sur les transactions (RC1 Lot 4b).

Additive et sans backfill : colonne nullable ``transactions.supplier_id``
(FK ``suppliers.id``, ``ON DELETE SET NULL``) + index. Les écritures
historiques restent à NULL ; seules les confirmations postérieures au
déploiement (bot et voie manuelle) posent le lien.

Risques : l'ajout d'une colonne nullable est quasi instantané ; la création
de la FK valide les lignes existantes contre ``suppliers.id`` (toutes NULL,
donc aucune violation possible) sous un verrou bref sur ``transactions`` —
à exécuter hors pic en production. Downgrade : suppression index/FK/colonne
(perte du seul lien, aucune autre donnée touchée).

Revision ID: 0043_transactions_supplier_id
Revises: 0042_business_memberships_invitations
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0043_transactions_supplier_id"
down_revision: Union[str, Sequence[str], None] = "0042_business_memberships_invitations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    if not _has_table(table):
        return False
    return column in {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def _has_index(table: str, index: str) -> bool:
    if not _has_table(table):
        return False
    return index in {idx["name"] for idx in sa.inspect(op.get_bind()).get_indexes(table)}


def _fk_names(table: str) -> set[str]:
    if not _has_table(table):
        return set()
    return {
        fk["name"]
        for fk in sa.inspect(op.get_bind()).get_foreign_keys(table)
        if fk.get("name")
    }


def upgrade() -> None:
    if not _has_table("transactions"):
        return
    if not _has_column("transactions", "supplier_id"):
        op.add_column(
            "transactions",
            sa.Column("supplier_id", sa.String(36), nullable=True),
        )
    # SQLite ne sait pas ajouter une contrainte FK après coup (batch requis
    # et fragile sur les contraintes historiques sans nom) : même pattern
    # que 0020 — sur les bases SQLite de test, la FK est déclarée dans le
    # modèle ORM (create_all) ; PostgreSQL reçoit la contrainte ici.
    if op.get_bind().dialect.name == "sqlite":
        pass
    elif "fk_transactions_supplier_id" not in _fk_names("transactions"):
        op.create_foreign_key(
            "fk_transactions_supplier_id",
            "transactions",
            "suppliers",
            ["supplier_id"],
            ["id"],
            ondelete="SET NULL",
        )
    if not _has_index("transactions", "ix_transactions_supplier_id"):
        op.create_index(
            "ix_transactions_supplier_id", "transactions", ["supplier_id"]
        )


def downgrade() -> None:
    if not _has_table("transactions"):
        return
    if _has_index("transactions", "ix_transactions_supplier_id"):
        op.drop_index("ix_transactions_supplier_id", table_name="transactions")
    if op.get_bind().dialect.name == "sqlite":
        # La table migrée porte la FK (recréations batch historiques) :
        # DROP COLUMN nu échoue (« unknown column in foreign key ») —
        # la recopie batch retire colonne et FK ensemble.
        if _has_column("transactions", "supplier_id"):
            with op.batch_alter_table("transactions") as batch_op:
                batch_op.drop_column("supplier_id")
        return
    if "fk_transactions_supplier_id" in _fk_names("transactions"):
        op.drop_constraint(
            "fk_transactions_supplier_id", "transactions", type_="foreignkey"
        )
    if _has_column("transactions", "supplier_id"):
        op.drop_column("transactions", "supplier_id")
