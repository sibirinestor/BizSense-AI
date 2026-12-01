"""Secret MFA en attente pour les rotations sûres.

Additive et réversible. Le secret actif reste valide tant que le nouveau code
TOTP n'a pas été prouvé ; `mfa_pending_secret` ne contient que la rotation en
cours.

Revision ID: 0027_admin_mfa_pending
Revises: 0026_suppliers_stock
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0027_admin_mfa_pending"
down_revision: Union[str, Sequence[str], None] = "0026_suppliers_stock"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns() -> set[str]:
    inspector = inspect(op.get_bind())
    if not inspector.has_table("users"):
        # Base historique partielle : la révision 0025 a déjà toléré ce cas.
        # Ne pas créer la table ici ; les migrations suivantes ou le schéma
        # applicatif s'en chargent.
        return set()
    return {column["name"] for column in inspector.get_columns("users")}


def upgrade() -> None:
    columns = _existing_columns()
    if not columns:
        return
    if "mfa_pending_secret" not in columns:
        op.add_column(
            "users",
            sa.Column("mfa_pending_secret", sa.String(length=128), nullable=True),
        )


def downgrade() -> None:
    if "mfa_pending_secret" in _existing_columns():
        op.drop_column("users", "mfa_pending_secret")
