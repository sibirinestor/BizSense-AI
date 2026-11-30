"""Fournisseurs, dettes fournisseurs et suivi de stock.

Ajout purement additif : trois nouvelles tables, une table de mouvements de
stock et trois colonnes optionnelles sur ``products``. Aucune donnée existante
n'est réécrite ; les produits existants restent vendables (``track_stock``
désactivé par défaut).

Comme les révisions 0023–0025, la migration tolère les bases historiques
partielles : elle ne crée que ce qui manque et n'ajoute une colonne que si elle
est absente.

Revision ID: 0026_suppliers_stock
Revises: 0025_admin_mfa
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0026_suppliers_stock"
down_revision: Union[str, Sequence[str], None] = "0025_admin_mfa"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(table: str) -> set[str]:
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table(table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    # Les bases historiques partielles (tests de migration, bases restaurées)
    # peuvent ne pas contenir les tables référencées : on ne crée une table que
    # si ses parents existent, comme pour les révisions 0023 à 0025.
    has_businesses = inspector.has_table("businesses")
    has_products = inspector.has_table("products")

    if has_businesses and not inspector.has_table("suppliers"):
        op.create_table(
            "suppliers",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "business_id",
                sa.String(36),
                sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("normalized_name", sa.String(160), nullable=False),
            sa.Column("phone_number", sa.String(32), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("business_id", "normalized_name", name="uq_suppliers_business_name"),
        )
        op.create_index("ix_suppliers_business_id", "suppliers", ["business_id"])
        op.create_index("ix_suppliers_normalized_name", "suppliers", ["normalized_name"])

    if has_businesses and inspector.has_table("suppliers") and not inspector.has_table("supplier_debts"):
        op.create_table(
            "supplier_debts",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "business_id",
                sa.String(36),
                sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "supplier_id",
                sa.String(36),
                sa.ForeignKey("suppliers.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("description", sa.String(255), nullable=True),
            sa.Column("original_amount", sa.Integer(), nullable=False),
            sa.Column("outstanding_amount", sa.Integer(), nullable=False),
            sa.Column("currency", sa.String(8), nullable=False, server_default="XOF"),
            sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("status", sa.String(32), nullable=False, server_default="open"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("original_amount > 0", name="ck_supplier_debts_original_positive"),
            sa.CheckConstraint(
                "outstanding_amount >= 0", name="ck_supplier_debts_outstanding_non_negative"
            ),
        )
        op.create_index("ix_supplier_debts_business_id", "supplier_debts", ["business_id"])
        op.create_index("ix_supplier_debts_supplier_id", "supplier_debts", ["supplier_id"])
        op.create_index(
            "ix_supplier_debts_business_status", "supplier_debts", ["business_id", "status"]
        )

    if (
        has_businesses
        and inspector.has_table("supplier_debts")
        and inspector.has_table("transactions")
        and not inspector.has_table("supplier_debt_payments")
    ):
        op.create_table(
            "supplier_debt_payments",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "business_id",
                sa.String(36),
                sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "supplier_debt_id",
                sa.String(36),
                sa.ForeignKey("supplier_debts.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "transaction_id",
                sa.String(36),
                sa.ForeignKey("transactions.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("amount", sa.Integer(), nullable=False),
            sa.Column("payment_method", sa.String(32), nullable=False),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("amount > 0", name="ck_supplier_debt_payments_amount_positive"),
        )
        op.create_index(
            "ix_supplier_debt_payments_business_id", "supplier_debt_payments", ["business_id"]
        )
        op.create_index(
            "ix_supplier_debt_payments_supplier_debt_id",
            "supplier_debt_payments",
            ["supplier_debt_id"],
        )
        op.create_index(
            "ix_supplier_debt_payments_transaction_id",
            "supplier_debt_payments",
            ["transaction_id"],
        )

    if has_businesses and has_products and not inspector.has_table("stock_movements"):
        op.create_table(
            "stock_movements",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "business_id",
                sa.String(36),
                sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "product_id",
                sa.String(36),
                sa.ForeignKey("products.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("movement_type", sa.String(16), nullable=False),
            sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
            sa.Column("unit_cost", sa.Integer(), nullable=True),
            sa.Column("reason", sa.String(255), nullable=True),
            sa.Column("reference_type", sa.String(32), nullable=True),
            sa.Column("reference_id", sa.String(36), nullable=True),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("quantity > 0", name="ck_stock_movements_quantity_positive"),
        )
        op.create_index("ix_stock_movements_business_id", "stock_movements", ["business_id"])
        op.create_index("ix_stock_movements_product_id", "stock_movements", ["product_id"])
        op.create_index(
            "ix_stock_movements_product_date", "stock_movements", ["product_id", "occurred_at"]
        )

    product_columns = _existing_columns("products") if has_products else set()
    if not has_products:
        return
    if "track_stock" not in product_columns:
        op.add_column(
            "products",
            sa.Column(
                "track_stock", sa.Boolean(), nullable=False, server_default=sa.false()
            ),
        )
    if "quantity" not in product_columns:
        op.add_column(
            "products",
            sa.Column(
                "quantity", sa.Numeric(12, 3), nullable=False, server_default="0"
            ),
        )
    if "low_stock_threshold" not in product_columns:
        op.add_column(
            "products", sa.Column("low_stock_threshold", sa.Numeric(12, 3), nullable=True)
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    product_columns = _existing_columns("products")
    for column in ("low_stock_threshold", "quantity", "track_stock"):
        if column in product_columns:
            op.drop_column("products", column)

    if inspector.has_table("stock_movements"):
        op.drop_table("stock_movements")
    if inspector.has_table("supplier_debt_payments"):
        op.drop_table("supplier_debt_payments")
    if inspector.has_table("supplier_debts"):
        op.drop_table("supplier_debts")
    if inspector.has_table("suppliers"):
        op.drop_table("suppliers")
