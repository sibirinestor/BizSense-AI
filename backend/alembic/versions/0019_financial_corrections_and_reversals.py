"""Lot 2 — corrections tracées et annulations par écriture de reversal.

Additive et réversible : ajoute le lien ``reversal_of_id`` sur les transactions
(unicité : une seule annulation par opération) et la table d'historique des
corrections. Aucune donnée existante n'est réécrite.

Revision ID: 0019_financial_corrections_and_reversals
Revises: 0018_whatsapp_onboarding
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0019_financial_corrections_and_reversals"
down_revision: Union[str, Sequence[str], None] = "0018_whatsapp_onboarding"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_column(inspector, table: str, column: str) -> bool:
    return _has_table(inspector, table) and column in {
        c["name"] for c in inspector.get_columns(table)
    }


def _has_unique(inspector, table: str, name: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(u["name"] == name for u in inspector.get_unique_constraints(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _has_table(inspector, "transactions") and not _has_column(
        inspector, "transactions", "reversal_of_id"
    ):
        op.add_column(
            "transactions",
            sa.Column(
                "reversal_of_id",
                sa.String(length=36),
                nullable=True,
            ),
        )
        op.create_index("uq_transaction_reversal_of", "transactions", ["reversal_of_id"], unique=True)

    inspector = sa.inspect(bind)
    if not _has_table(inspector, "transaction_corrections"):
        op.create_table(
            "transaction_corrections",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "business_id",
                sa.String(length=36),
                sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "transaction_id",
                sa.String(length=36),
                sa.ForeignKey("transactions.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "actor_user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("before_json", sa.Text(), nullable=False),
            sa.Column("after_json", sa.Text(), nullable=False),
            sa.Column("corrected_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_transaction_corrections_transaction_id",
            "transaction_corrections",
            ["transaction_id"],
        )
        op.create_index(
            "ix_transaction_corrections_business_id",
            "transaction_corrections",
            ["business_id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, "transaction_corrections"):
        op.drop_table("transaction_corrections")

    inspector = sa.inspect(bind)
    if not _has_column(inspector, "transactions", "reversal_of_id"):
        return
    indexes = {ix["name"] for ix in inspector.get_indexes("transactions")}
    if "uq_transaction_reversal_of" in indexes:
        op.drop_index("uq_transaction_reversal_of", table_name="transactions")

    if bind.dialect.name == "postgresql":
        # PostgreSQL supprime proprement une colonne nullable, y compris après
        # suppression de la contrainte par la migration 0020.
        op.drop_column("transactions", "reversal_of_id")
        return

    # SQLite : la recopie batch échoue sur les contraintes historiques sans nom
    # et ne peut pas supprimer une colonne référencée par une FK. On conserve la
    # colonne inerte ; seul l'index unique est retiré. Stratégie documentée et
    # validée par les tests SQLite du projet.
    return
