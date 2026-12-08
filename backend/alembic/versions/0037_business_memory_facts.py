"""Faits de mémoire métier par commerce (Phase 2).

Ajout purement additif : une nouvelle table `business_memory_facts`.
Aucune donnée existante n'est réécrite ; les tables financières ne sont
pas touchées. Les faits sont une mémoire déclarative (provisoire ou
confirmée par le commerçant), jamais une source d'écriture financière.

Downgrade : supprime la table et ses index. Les faits de mémoire ne sont
pas des preuves comptables conservées (contrairement aux révisions 0005/
0007) : leur suppression au downgrade est documentée et assumée.

Revision ID: 0037_business_memory_facts
Revises: 0036_pending_confirmation_updated_at
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0037_business_memory_facts"
down_revision: Union[str, Sequence[str], None] = "0036_pending_confirmation_updated_at"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, table: str) -> bool:
    return inspector.has_table(table)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table("businesses"):
        return
    if _has_table(inspector, "business_memory_facts"):
        return

    active_where = sa.text("status IN ('provisional', 'confirmed') AND active_key IS NOT NULL")
    op.create_table(
        "business_memory_facts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("fact_key", sa.String(120), nullable=False),
        sa.Column("product_id", sa.String(36), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("supplier_id", sa.String(36), sa.ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("subject_label", sa.String(255), nullable=True),
        sa.Column("value_json", sa.Text(), nullable=False),
        sa.Column("value_text", sa.String(512), nullable=True),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="merchant_statement"),
        sa.Column("source_message_id", sa.String(36), sa.ForeignKey("messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_transaction_id", sa.String(36), sa.ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confidence_level", sa.String(16), nullable=False, server_default="medium"),
        sa.Column("status", sa.String(32), nullable=False, server_default="provisional"),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supersedes_id", sa.String(36), sa.ForeignKey("business_memory_facts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("active_key", sa.String(255), nullable=True),
        sa.Column("idempotency_key", sa.String(255), nullable=True),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('provisional', 'confirmed', 'superseded', 'expired')",
            name="ck_bmf_status",
        ),
        sa.CheckConstraint(
            "confidence_level IN ('high', 'medium', 'low')",
            name="ck_bmf_confidence",
        ),
        sa.CheckConstraint(
            "category IN ('business_profile', 'product', 'customer', 'supplier', 'preference', 'context')",
            name="ck_bmf_category",
        ),
    )
    op.create_index("ix_bmf_business_category", "business_memory_facts", ["business_id", "category"])
    op.create_index("ix_bmf_business_fact_key", "business_memory_facts", ["business_id", "fact_key"])
    op.create_index("ix_bmf_business_product", "business_memory_facts", ["business_id", "product_id"])
    op.create_index("ix_bmf_business_customer", "business_memory_facts", ["business_id", "customer_id"])
    op.create_index("ix_bmf_business_supplier", "business_memory_facts", ["business_id", "supplier_id"])
    op.create_index("ix_bmf_business_status", "business_memory_facts", ["business_id", "status"])
    op.create_index(
        "uq_bmf_business_active_key",
        "business_memory_facts",
        ["business_id", "active_key"],
        unique=True,
        sqlite_where=active_where,
        postgresql_where=active_where,
    )
    op.create_index(
        "uq_bmf_business_idempotency",
        "business_memory_facts",
        ["business_id", "idempotency_key"],
        unique=True,
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table("business_memory_facts"):
        return
    op.drop_table("business_memory_facts")
