"""Ajout de updated_at sur les aperçus de confirmation.

Revision ID: 0036_pending_confirmation_updated_at
Revises: 0035_job_runs
Create Date: 2026-12-04
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0036_pending_confirmation_updated_at"
down_revision: Union[str, Sequence[str], None] = "0035_job_runs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    if not _has_table(table):
        return False
    return column in {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_table("pending_confirmations"):
        return
    if _has_column("pending_confirmations", "updated_at"):
        return

    # SQLite refuse d'ajouter une colonne NOT NULL avec une valeur par défaut
    # non constante (CURRENT_TIMESTAMP). On crée donc d'abord la colonne
    # nullable, on initialise les lignes existantes, puis on renforce la
    # contrainte via une reconstruction de table (batch mode).
    with op.batch_alter_table("pending_confirmations") as batch_op:
        batch_op.add_column(
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True)
        )

    op.execute("UPDATE pending_confirmations SET updated_at = created_at")

    with op.batch_alter_table("pending_confirmations") as batch_op:
        batch_op.alter_column(
            "updated_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        )


def downgrade() -> None:
    if not _has_table("pending_confirmations"):
        return
    if not _has_column("pending_confirmations", "updated_at"):
        return
    with op.batch_alter_table("pending_confirmations") as batch_op:
        batch_op.drop_column("updated_at")
