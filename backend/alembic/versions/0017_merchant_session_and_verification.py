"""Session marchand révocable + vérification e-mail à usage unique.

Additif, réversible et sans backfill destructif. Les anciens comptes ont
``auth_token_version=0`` et ``verification_nonce=NULL``. Les anciens JWT sans
``ver`` restent compatibles seulement lorsque la version marchand courante est 0.
Aucune connexion distante ni migration Neon n'est lancée par cette révision.

Revision ID: 0017_merchant_session_and_verification
Revises: 0016_opening_balance_effective_at
Create Date: 2026-11-27 00:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0017_merchant_session_and_verification"
down_revision: Union[str, Sequence[str], None] = "0016_opening_balance_effective_at"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, table: str) -> bool:
    return table in inspector.get_table_names()


def _has_column(inspector, table: str, column: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return column in {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, "users") and not _has_column(inspector, "users", "auth_token_version"):
        op.add_column(
            "users",
            sa.Column(
                "auth_token_version",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
        )
    inspector = sa.inspect(bind)
    if _has_table(inspector, "users") and not _has_column(inspector, "users", "verification_nonce"):
        op.add_column(
            "users",
            sa.Column("verification_nonce", sa.String(length=64), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_column(inspector, "users", "verification_nonce"):
        op.drop_column("users", "verification_nonce")
    inspector = sa.inspect(bind)
    if _has_column(inspector, "users", "auth_token_version"):
        op.drop_column("users", "auth_token_version")
