"""Unités tarifaires (STT par minute), durée audio, devise réelle et archivage.

Additive et réversible. Aucune donnée existante n'est modifiée ni supprimée :
les nouvelles colonnes sont nulles ou portent une valeur par défaut compatible
avec les lignes historiques (``per_million_tokens``).

Revision ID: 0039_ai_pricing_units
Revises: 0037_product_image_url
Intégration Admin dans origin/dev : ancienne 0037_ai_pricing_units rechaînée après 0037_product_image_url. Opérations inchangées.
Revises: 0036_pending_confirmation_updated_at
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0039_ai_pricing_units"
down_revision: Union[str, Sequence[str], None] = "0037_product_image_url"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    if not _has_table(table):
        return False
    return column in {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}


def _has_index(table: str, index: str) -> bool:
    if not _has_table(table):
        return False
    return index in {idx["name"] for idx in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    if _has_table("ai_prices"):
        if not _has_column("ai_prices", "pricing_unit"):
            op.add_column(
                "ai_prices",
                sa.Column(
                    "pricing_unit",
                    sa.String(length=32),
                    nullable=False,
                    server_default="per_million_tokens",
                ),
            )
        if not _has_column("ai_prices", "unit_price"):
            op.add_column(
                "ai_prices",
                sa.Column("unit_price", sa.Numeric(20, 8), nullable=True),
            )
    if _has_table("ai_usage_records"):
        if not _has_column("ai_usage_records", "actual_currency"):
            op.add_column(
                "ai_usage_records",
                sa.Column("actual_currency", sa.String(length=8), nullable=True),
            )
        if not _has_column("ai_usage_records", "audio_duration_seconds"):
            op.add_column(
                "ai_usage_records",
                sa.Column("audio_duration_seconds", sa.Numeric(12, 3), nullable=True),
            )
        if not _has_index("ai_usage_records", "ix_ai_usage_records_billing_reference"):
            op.create_index(
                "ix_ai_usage_records_billing_reference",
                "ai_usage_records",
                ["billing_reference"],
            )
        if not _has_index("ai_usage_records", "ix_ai_usage_records_status_created"):
            op.create_index(
                "ix_ai_usage_records_status_created",
                "ai_usage_records",
                ["status", "created_at"],
            )
    if _has_table("ai_quotas") and not _has_column("ai_quotas", "archived_at"):
        op.add_column(
            "ai_quotas",
            sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    if _has_table("ai_quotas") and _has_column("ai_quotas", "archived_at"):
        op.drop_column("ai_quotas", "archived_at")
    if _has_table("ai_usage_records"):
        if _has_index("ai_usage_records", "ix_ai_usage_records_status_created"):
            op.drop_index("ix_ai_usage_records_status_created", table_name="ai_usage_records")
        if _has_index("ai_usage_records", "ix_ai_usage_records_billing_reference"):
            op.drop_index("ix_ai_usage_records_billing_reference", table_name="ai_usage_records")
        if _has_column("ai_usage_records", "audio_duration_seconds"):
            op.drop_column("ai_usage_records", "audio_duration_seconds")
        if _has_column("ai_usage_records", "actual_currency"):
            op.drop_column("ai_usage_records", "actual_currency")
    if _has_table("ai_prices"):
        if _has_column("ai_prices", "unit_price"):
            op.drop_column("ai_prices", "unit_price")
        if _has_column("ai_prices", "pricing_unit"):
            op.drop_column("ai_prices", "pricing_unit")
