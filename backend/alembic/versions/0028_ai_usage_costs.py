"""Suivi des coûts, quotas et tarifs IA.

Additive et réversible. Aucune donnée existante n'est supprimée : les lignes de
quota des mois précédents et les enregistrements d'usage sont conservés. Les
tables ne sont créées que si elles sont absentes : une base de test peut déjà
contenir le schéma applicatif complet (``Base.metadata.create_all``) avant
l'application des migrations.

Les références ``merchant_id`` / ``user_id`` restent des identifiants souples :
aucune clé étrangère n'est ajoutée, afin de pouvoir tracer un appel système ou
un appel dont l'objet métier a été supprimé.

Revision ID: 0028_ai_usage_costs
Revises: 0027_admin_mfa_pending
"""

from __future__ import annotations

import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0028_ai_usage_costs"
down_revision: Union[str, Sequence[str], None] = "0027_admin_mfa_pending"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

logger = logging.getLogger(__name__)

OLD_UNIQUE = "uq_ai_quotas_merchant_feature"
NEW_UNIQUE = "uq_ai_quotas_merchant_feature_period"


def _has_table(name: str) -> bool:
    return inspect(op.get_bind()).has_table(name)


def _columns(table: str) -> set[str]:
    return {column["name"] for column in inspect(op.get_bind()).get_columns(table)}


def _unique_names(table: str) -> set[str]:
    """Noms des contraintes *et* index uniques (SQLite les reflète parfois ainsi)."""
    inspector = inspect(op.get_bind())
    names = {
        constraint.get("name")
        for constraint in inspector.get_unique_constraints(table)
        if constraint.get("name")
    }
    names.update(
        index["name"]
        for index in inspector.get_indexes(table)
        if index.get("unique") and index.get("name")
    )
    return names


def _created_at(name: str = "created_at") -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP"),
    )


def _month_start_sql(dialect: str, plus_month: bool = False) -> str:
    """Expression SQL portable de début de mois UTC (format de stockage SQLAlchemy)."""
    if dialect == "sqlite":
        modifier = "'now', 'start of month', '+1 month'" if plus_month else "'now', 'start of month'"
        return f"strftime('%Y-%m-%d 00:00:00.000000', {modifier})"
    expression = "date_trunc('month', CURRENT_TIMESTAMP)"
    if plus_month:
        expression += " + interval '1 month'"
    return expression


def upgrade() -> None:
    dialect = op.get_bind().dialect.name

    if not _has_table("ai_usage_records"):
        op.create_table(
            "ai_usage_records",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column("access_provider", sa.String(length=64), nullable=True),
            sa.Column("model_provider", sa.String(length=64), nullable=True),
            sa.Column("model", sa.String(length=128), nullable=False),
            sa.Column("merchant_id", sa.String(length=36), nullable=True),
            sa.Column("user_id", sa.String(length=36), nullable=True),
            sa.Column(
                "feature",
                sa.String(length=64),
                nullable=False,
                server_default="unknown",
            ),
            sa.Column(
                "call_type",
                sa.String(length=16),
                nullable=False,
                server_default="llm",
            ),
            sa.Column("input_tokens", sa.Integer(), nullable=True),
            sa.Column("output_tokens", sa.Integer(), nullable=True),
            sa.Column("total_tokens", sa.Integer(), nullable=True),
            sa.Column("cached_tokens", sa.Integer(), nullable=True),
            sa.Column("estimated_cost", sa.Numeric(20, 8), nullable=True),
            sa.Column("currency", sa.String(length=8), nullable=True),
            sa.Column("latency_ms", sa.Integer(), nullable=True),
            sa.Column(
                "status",
                sa.String(length=32),
                nullable=False,
                server_default="success",
            ),
            sa.Column(
                "measurement",
                sa.String(length=16),
                nullable=False,
                server_default="estimated",
            ),
            sa.Column(
                "token_measurement",
                sa.String(length=16),
                nullable=False,
                server_default="unavailable",
            ),
            sa.Column(
                "cost_kind",
                sa.String(length=16),
                nullable=False,
                server_default="unavailable",
            ),
            sa.Column("actual_cost", sa.Numeric(20, 8), nullable=True),
            sa.Column("billing_reference", sa.String(length=128), nullable=True),
            sa.Column("provider_request_id", sa.String(length=128), nullable=True),
            sa.Column("correlation_id", sa.String(length=128), nullable=True),
            _created_at(),
            sa.Index("ix_ai_usage_records_merchant_created", "merchant_id", "created_at"),
            sa.Index("ix_ai_usage_records_user_created", "user_id", "created_at"),
            sa.Index("ix_ai_usage_records_provider_model_created", "provider", "model", "created_at"),
            sa.Index("ix_ai_usage_records_feature_created", "feature", "created_at"),
            sa.Index("ix_ai_usage_records_correlation_id", "correlation_id"),
            sa.Index("ix_ai_usage_records_provider_request_id", "provider_request_id"),
        )
    else:
        existing = _columns("ai_usage_records")
        if "token_measurement" not in existing:
            op.add_column(
                "ai_usage_records",
                sa.Column(
                    "token_measurement",
                    sa.String(length=16),
                    nullable=False,
                    server_default="unavailable",
                ),
            )
        if "cost_kind" not in existing:
            op.add_column(
                "ai_usage_records",
                sa.Column(
                    "cost_kind",
                    sa.String(length=16),
                    nullable=False,
                    server_default="unavailable",
                ),
            )
        if "actual_cost" not in existing:
            op.add_column(
                "ai_usage_records", sa.Column("actual_cost", sa.Numeric(20, 8), nullable=True)
            )
        if "billing_reference" not in existing:
            op.add_column(
                "ai_usage_records",
                sa.Column("billing_reference", sa.String(length=128), nullable=True),
            )

    if not _has_table("ai_quotas"):
        op.create_table(
            "ai_quotas",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "merchant_id",
                sa.String(length=36),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "feature",
                sa.String(length=64),
                nullable=False,
                server_default="unknown",
            ),
            sa.Column(
                "period_start",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.Column(
                "period_end",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.Column(
                "period_timezone",
                sa.String(length=64),
                nullable=False,
                server_default="UTC",
            ),
            sa.Column("limit", sa.Integer(), nullable=True),
            sa.Column("used", sa.Integer(), nullable=False, server_default="0"),
            _created_at(),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.UniqueConstraint("merchant_id", "feature", "period_start", name=NEW_UNIQUE),
        )
    else:
        existing = _columns("ai_quotas")
        uniques = _unique_names("ai_quotas")
        added_period = "period_start" not in existing
        missing_columns = any(
            column not in existing for column in ("period_start", "period_end", "period_timezone")
        )
        swap_unique = (
            OLD_UNIQUE in uniques and NEW_UNIQUE not in uniques
        ) or NEW_UNIQUE not in uniques

        if missing_columns or swap_unique:
            # SQLite refuse `ADD COLUMN ... NOT NULL DEFAULT CURRENT_TIMESTAMP`
            # sur une table déjà remplie : le batch recrée la table en
            # conservant les lignes, et applique les valeurs par défaut.
            with op.batch_alter_table("ai_quotas") as batch:
                if "period_start" not in existing:
                    batch.add_column(
                        sa.Column(
                            "period_start",
                            sa.DateTime(timezone=True),
                            nullable=False,
                            server_default=sa.text("CURRENT_TIMESTAMP"),
                        )
                    )
                if "period_end" not in existing:
                    batch.add_column(
                        sa.Column(
                            "period_end",
                            sa.DateTime(timezone=True),
                            nullable=False,
                            server_default=sa.text("CURRENT_TIMESTAMP"),
                        )
                    )
                if "period_timezone" not in existing:
                    batch.add_column(
                        sa.Column(
                            "period_timezone",
                            sa.String(length=64),
                            nullable=False,
                            server_default="UTC",
                        )
                    )
                if OLD_UNIQUE in uniques and NEW_UNIQUE not in uniques:
                    batch.drop_constraint(OLD_UNIQUE, type_="unique")
                if NEW_UNIQUE not in uniques:
                    batch.create_unique_constraint(
                        NEW_UNIQUE, ["merchant_id", "feature", "period_start"]
                    )

        if added_period:
            # Rattachement des compteurs historiques au mois courant : aucune
            # ligne n'est supprimée ni remise à zéro.
            op.execute(
                sa.text(
                    "UPDATE ai_quotas SET period_start = "
                    f"{_month_start_sql(dialect)}, period_end = "
                    f"{_month_start_sql(dialect, plus_month=True)}, "
                    "period_timezone = 'UTC'"
                )
            )

    if not _has_table("ai_prices"):
        op.create_table(
            "ai_prices",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column("model", sa.String(length=128), nullable=False),
            sa.Column(
                "input_price_per_million",
                sa.Numeric(20, 8),
                nullable=False,
                server_default="0",
            ),
            sa.Column(
                "output_price_per_million",
                sa.Numeric(20, 8),
                nullable=False,
                server_default="0",
            ),
            sa.Column("cached_price_per_million", sa.Numeric(20, 8), nullable=True),
            sa.Column(
                "currency",
                sa.String(length=8),
                nullable=False,
                server_default="USD",
            ),
            sa.Column(
                "is_active",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            _created_at(),
            sa.Column(
                "effective_from",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            ),
            sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint(
                "provider",
                "model",
                "effective_from",
                name="uq_ai_prices_provider_model_effective_from",
            ),
            sa.Index("ix_ai_prices_effective", "provider", "model", "is_active", "effective_from"),
        )


def downgrade() -> None:
    """Retour défensif : jamais d'échec sur un schéma partiellement migré."""
    for table in ("ai_prices", "ai_quotas", "ai_usage_records"):
        if not _has_table(table):
            continue
        try:
            op.drop_table(table)
        except Exception:
            logger.warning("0028 downgrade: table %s non supprimée", table, exc_info=True)
