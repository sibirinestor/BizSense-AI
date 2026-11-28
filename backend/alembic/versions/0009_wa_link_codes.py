"""WhatsApp secure account linking codes.

Revision ID: 0009_wa_link_codes
Revises: 0008_p0_ai_analyses
Create Date: 2026-11-24 00:00:09
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009_wa_link_codes"
down_revision: Union[str, Sequence[str], None] = "0008_p0_ai_analyses"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if _has_table(inspector, "whatsapp_link_codes"):
        return

    op.create_table(
        "whatsapp_link_codes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash", name="uq_whatsapp_link_codes_code_hash"),
    )
    op.create_index(
        "ix_whatsapp_link_codes_code_hash", "whatsapp_link_codes", ["code_hash"]
    )
    op.create_index(
        "ix_whatsapp_link_codes_user_id", "whatsapp_link_codes", ["user_id"]
    )
    op.create_index(
        "ix_whatsapp_link_codes_business_id", "whatsapp_link_codes", ["business_id"]
    )


def downgrade() -> None:
    # Les codes sont une preuve d'association: on ne les supprime pas.
    pass
