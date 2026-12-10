"""Unicité de l'abonnement actif par entreprise (index partiel unique).

Une entreprise ne peut pas avoir deux abonnements simultanés dans les statuts
« en cours » (trial / active / past_due). L'index partiel unique porte la
règle côté PostgreSQL ; l'API applique le même contrôle avant insertion
(protection SQLite/tests et message d'erreur clair 409).

Additive et réversible : downgrade supprime l'index, ne touche pas aux données.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0039_subscription_active_uniqueness"
down_revision: Union[str, Sequence[str], None] = "0038_superadmin"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX_NAME = "uq_business_subscriptions_active_business"
TABLE = "business_subscriptions"
ACTIVE_WHERE = "status IN ('trial', 'active', 'past_due')"


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _index_exists(name: str) -> bool:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        row = bind.execute(
            sa.text("SELECT 1 FROM pg_indexes WHERE indexname = :n"),
            {"n": name},
        ).fetchone()
        return row is not None
    return name in {i["name"] for i in sa.inspect(bind).get_indexes(TABLE)}


def upgrade() -> None:
    if not _has_table(TABLE) or _index_exists(INDEX_NAME):
        return
    op.execute(
        sa.text(
            f"CREATE UNIQUE INDEX {INDEX_NAME} ON {TABLE} (business_id) WHERE {ACTIVE_WHERE}"
        )
    )


def downgrade() -> None:
    if not _has_table(TABLE) or not _index_exists(INDEX_NAME):
        return
    op.execute(sa.text(f"DROP INDEX {INDEX_NAME}"))
