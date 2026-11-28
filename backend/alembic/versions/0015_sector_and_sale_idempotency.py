"""Ajoute le secteur du commerce et l'idempotence des ventes.

Deux besoins concrets du MVP :

- ``businesses.sector`` : le formulaire d'inscription demande le secteur
  d'activité. La valeur est déclarative et facultative ; aucun calcul ne s'en
  déduit.
- ``sales.idempotency_key`` : ``POST /api/sales`` acceptait les doublons en cas
  de retry réseau ou de double clic. La contrainte d'unicité
  ``(business_id, idempotency_key)`` rend le rejeu inoffensif. Les valeurs NULL
  restent autorisées (aucune clé fournie = pas de dédoublonnage).

Révisions
----------
Revision ID: 0015_sector_and_sale_idempotency
Revises: 0014_normalize_user_role_values
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015_sector_and_sale_idempotency"
down_revision: Union[str, Sequence[str], None] = "0014_normalize_user_role_values"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_column(inspector, table: str, column: str) -> bool:
    return column in {item["name"] for item in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_column(inspector, "businesses", "sector"):
        op.add_column("businesses", sa.Column("sector", sa.String(length=64), nullable=True))

    if not _has_column(inspector, "sales", "idempotency_key"):
        op.add_column("sales", sa.Column("idempotency_key", sa.String(length=255), nullable=True))
        op.create_index(
            "ix_sales_idempotency_key", "sales", ["idempotency_key"], unique=False
        )
        # Index unique plutôt que contrainte : SQLite ne sait pas ajouter une
        # contrainte à une table existante, l'index donne la même garantie sur
        # PostgreSQL et SQLite.
        op.create_index(
            "uq_sales_business_idempotency",
            "sales",
            ["business_id", "idempotency_key"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _has_column(inspector, "sales", "idempotency_key"):
        op.drop_index("uq_sales_business_idempotency", table_name="sales")
        op.drop_index("ix_sales_idempotency_key", table_name="sales")
        op.drop_column("sales", "idempotency_key")

    if _has_column(inspector, "businesses", "sector"):
        op.drop_column("businesses", "sector")
