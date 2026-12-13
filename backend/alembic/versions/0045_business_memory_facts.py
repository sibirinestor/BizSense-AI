"""Mémoire métier explicite v1 (RC1 §15) : table ``business_memory_facts``.

Additive : crée la table neuve uniquement, aucune FK ajoutée aux tables
existantes, aucun backfill (les faits ne naissent que d'une instruction
explicite du commerçant). SQLite-safe : ``create_table`` simple et index
classiques ; l'unicité du fait actif par (commerce, clé, sujet) est
appliquée par le service (supersede), pas par un index partiel.

Revision ID: 0045_business_memory_facts
Revises: 0044_product_packaging
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0045_business_memory_facts"
down_revision: Union[str, Sequence[str], None] = "0044_product_packaging"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "business_memory_facts"


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table(TABLE):
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "business_id",
            sa.String(36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "subject_customer_id",
            sa.String(36),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("fact_key", sa.String(64), nullable=False),
        sa.Column("value_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(16), nullable=False, server_default="confirmed"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "fact_key IN ('business.default_payment_method', "
            "'customer.default_payment_method')",
            name="ck_business_memory_facts_fact_key",
        ),
        sa.CheckConstraint(
            "status IN ('confirmed', 'forgotten')",
            name="ck_business_memory_facts_status",
        ),
    )
    op.create_index(
        "ix_business_memory_facts_business_id", TABLE, ["business_id"]
    )
    op.create_index("ix_business_memory_facts_user_id", TABLE, ["user_id"])
    op.create_index(
        "ix_business_memory_facts_subject_customer_id",
        TABLE,
        ["subject_customer_id"],
    )
    op.create_index("ix_business_memory_facts_fact_key", TABLE, ["fact_key"])


def downgrade() -> None:
    if _has_table(TABLE):
        op.drop_table(TABLE)
