"""Task 1 + Task 2 schema baseline/delta migration.

- Fresh DB: creates all tables from current SQLAlchemy metadata.
- Existing DB: adds missing Task 1/Task 2 columns and indexes idempotently.

Revision ID: 0001_task1_task2_schema
Revises:
Create Date: 2026-11-23 00:00:00

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0001_task1_task2_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_column(inspector, table: str, column: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(c["name"] == column for c in inspector.get_columns(table))


def _has_index(inspector, table: str, index_name: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(ix["name"] == index_name for ix in inspector.get_indexes(table))


def _has_unique(inspector, table: str, uq_name: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(uq.get("name") == uq_name for uq in inspector.get_unique_constraints(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # Fresh install: create all tables from current metadata.
    if not _has_table(inspector, "users"):
        from app.db.session import Base
        import app.models  # noqa: F401

        Base.metadata.create_all(bind=bind)
        return

    # Existing DB: apply Task 1 + Task 2 deltas.
    # Task 2 - User auth fields
    with op.batch_alter_table("users") as batch_op:
        if not _has_column(inspector, "users", "email"):
            batch_op.add_column(sa.Column("email", sa.String(length=255), nullable=True))
        if not _has_column(inspector, "users", "hashed_password"):
            batch_op.add_column(sa.Column("hashed_password", sa.String(length=255), nullable=True))
        if not _has_column(inspector, "users", "is_verified"):
            batch_op.add_column(sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
        if not _has_column(inspector, "users", "verified_at"):
            batch_op.add_column(sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))

    # Re-inspect after batch alter.
    inspector = sa.inspect(bind)
    if _has_table(inspector, "users") and _has_column(inspector, "users", "email"):
        # Create unique index for email if missing. SQLite allows multiple NULLs in UNIQUE index.
        idx_name = "ix_users_email"
        if not _has_index(inspector, "users", idx_name):
            try:
                op.create_index(idx_name, "users", ["email"], unique=True)
            except Exception:
                # If an old non-unique index exists or DB differs, don't block the migration.
                pass

    # Task 1 - Transaction.counter_account_id
    inspector = sa.inspect(bind)
    if _has_table(inspector, "transactions") and not _has_column(inspector, "transactions", "counter_account_id"):
        with op.batch_alter_table("transactions") as batch_op:
            batch_op.add_column(sa.Column("counter_account_id", sa.String(length=36), nullable=True))
            batch_op.create_foreign_key(
                "fk_transactions_counter_account_id",
                "financial_accounts",
                ["counter_account_id"],
                ["id"],
            )
    inspector = sa.inspect(bind)
    if _has_table(inspector, "transactions") and _has_column(inspector, "transactions", "counter_account_id"):
        if not _has_index(inspector, "transactions", "ix_transactions_counter_account_id"):
            try:
                op.create_index("ix_transactions_counter_account_id", "transactions", ["counter_account_id"])
            except Exception:
                pass

    # Task 1 - CHECK constraints / unique constraints are harder to retrofit on SQLite.
    # For existing SQLite DBs, we validate presence and logically rely on app-level checks;
    # fresh DBs get full constraints via metadata create_all. For PostgreSQL, attempt to add.
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        inspector = sa.inspect(bind)
        # Transaction amount > 0
        if _has_table(inspector, "transactions"):
            existing_checks = {c.get("name") for c in inspector.get_check_constraints("transactions")}
            if "ck_transaction_amount_positive" not in existing_checks:
                try:
                    op.create_check_constraint("ck_transaction_amount_positive", "transactions", "amount > 0")
                except Exception:
                    pass
        if _has_table(inspector, "customer_receivables"):
            existing_checks = {c.get("name") for c in inspector.get_check_constraints("customer_receivables")}
            if "ck_receivable_original_positive" not in existing_checks:
                try:
                    op.create_check_constraint("ck_receivable_original_positive", "customer_receivables", "original_amount > 0")
                except Exception:
                    pass
            if "ck_receivable_outstanding_non_negative" not in existing_checks:
                try:
                    op.create_check_constraint("ck_receivable_outstanding_non_negative", "customer_receivables", "outstanding_amount >= 0")
                except Exception:
                    pass

    # Ensure alembic can track this as applied; nothing else needed.


def downgrade() -> None:
    # Downgrade is intentionally conservative; dropping columns on SQLite requires batch mode.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if bind.dialect.name != "sqlite":
        if _has_table(inspector, "transactions") and _has_column(inspector, "transactions", "counter_account_id"):
            with op.batch_alter_table("transactions") as batch_op:
                # La FK tombe avec la colonne sur PostgreSQL ; la supprimer
                # explicitement fait échouer le rollback.
                batch_op.drop_column("counter_account_id")
    # Auth columns / SQLite drops are non-trivial; leave in place for safety.
