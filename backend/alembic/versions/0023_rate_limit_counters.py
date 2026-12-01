"""Compteurs de rate limiting partagés.

Additive et réversible. Aucune donnée existante n’est modifiée.

Revision ID: 0023_rate_limit_counters
Revises: 0022_support_tickets
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0023_rate_limit_counters"
down_revision: Union[str, Sequence[str], None] = "0022_support_tickets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Certaines bases de test sont créées depuis les modèles SQLAlchemy avant que
    # les migrations ne soient appliquées : la table peut donc déjà exister.
    # On ne recrée rien et on ne touche pas aux données existantes.
    if inspect(op.get_bind()).has_table("rate_limit_counters"):
        return
    op.create_table(
        "rate_limit_counters",
        sa.Column("key", sa.String(length=255), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    if inspect(op.get_bind()).has_table("rate_limit_counters"):
        op.drop_table("rate_limit_counters")
