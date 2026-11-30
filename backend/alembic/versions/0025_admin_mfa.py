"""MFA TOTP pour les comptes administrateurs.

Additive et réversible.

La révision 0001 crée toutes les tables depuis les modèles SQLAlchemy actuels :
sur une base neuve, les colonnes MFA existent donc déjà. On ajoute uniquement
celles qui manquent, sans jamais toucher aux données existantes.

Revision ID: 0025_admin_mfa
Revises: 0024_audit_log_immutability
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0025_admin_mfa"
down_revision: Union[str, Sequence[str], None] = "0024_audit_log_immutability"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = (
    ("mfa_enabled", sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false())),
    ("mfa_secret", sa.Column("mfa_secret", sa.String(length=128), nullable=True)),
    ("mfa_recovery_codes_json", sa.Column("mfa_recovery_codes_json", sa.Text(), nullable=True)),
)


def _existing_columns() -> set[str]:
    inspector = inspect(op.get_bind())
    if not inspector.has_table("users"):
        return set()
    return {column["name"] for column in inspector.get_columns("users")}


def upgrade() -> None:
    if not inspect(op.get_bind()).has_table("users"):
        return
    existing = _existing_columns()
    for name, column in COLUMNS:
        if name not in existing:
            op.add_column("users", column)


def downgrade() -> None:
    existing = _existing_columns()
    for name, _column in reversed(COLUMNS):
        if name in existing:
            op.drop_column("users", name)
