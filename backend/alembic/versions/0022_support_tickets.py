"""Tickets de support administratifs.

Additive et réversible. Aucune donnée existante n’est modifiée.

Revision ID: 0022_support_tickets
Revises: 0021_financial_account_uniqueness
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022_support_tickets"
down_revision: Union[str, Sequence[str], None] = "0021_financial_account_uniqueness"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_table(inspector, "support_tickets"):
        op.create_table(
            "support_tickets",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("assigned_admin_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("subject", sa.String(length=160), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("priority", sa.String(length=16), nullable=False, server_default="normal"),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_support_tickets_status", "support_tickets", ["status"])
        op.create_index("ix_support_tickets_business", "support_tickets", ["business_id"])

    inspector = sa.inspect(bind)
    if not _has_table(inspector, "support_ticket_comments"):
        op.create_table(
            "support_ticket_comments",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("ticket_id", sa.String(length=36), sa.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False),
            sa.Column("author_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_support_comments_ticket", "support_ticket_comments", ["ticket_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, "support_ticket_comments"):
        op.drop_table("support_ticket_comments")
    if _has_table(inspector, "support_tickets"):
        op.drop_table("support_tickets")
