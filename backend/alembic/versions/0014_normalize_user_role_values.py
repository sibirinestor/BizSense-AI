"""Normalise les valeurs de ``users.role``.

Historique : la migration 0004 a créé ``users.role`` en ``String`` avec le
defaut serveur ``merchant_owner`` (valeur d'énumération), tandis que le modèle
SQLAlchemy ``Enum(UserRole)`` persistait les noms (``MERCHANT_OWNER``).
Les bases existantes pouvaient donc contenir les deux formes, ce qui provoquait
des ``LookupError`` à la lecture et rendait les requêtes par rôle inefficaces.

Cette migration aligne le stockage sur les **valeurs** d'énumération utilisées
par l'API (``merchant_owner``, ``admin``, ``support``, ``super_admin``).
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0014_normalize_user_role_values"
down_revision: Union[str, Sequence[str], None] = "0013_admin_foundation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (valeur historique, valeur normalisée)
_TO_VALUES = {
    "MERCHANT_OWNER": "merchant_owner",
    "ADMIN": "admin",
    "SUPPORT": "support",
    "SUPER_ADMIN": "super_admin",
}
_TO_NAMES = {value: name for name, value in _TO_VALUES.items()}


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_column(inspector, table: str, column: str) -> bool:
    return column in {item["name"] for item in inspector.get_columns(table)}


def _normalize(mapping: dict[str, str]) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _has_table(inspector, "users") or not _has_column(inspector, "users", "role"):
        return
    for old, new in mapping.items():
        bind.execute(
            sa.text("UPDATE users SET role = :new WHERE role = :old"),
            {"new": new, "old": old},
        )


def _set_default(default: str) -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _has_table(inspector, "users") or not _has_column(inspector, "users", "role"):
        return
    # Important : ne pas renvoyer le server_default inspecté via sa.text(f"'{current}'").
    # Sur PostgreSQL, l'inspecteur renvoie une forme dialectale comme
    # "'merchant_owner'::character varying", ce qui casserait le quoting.
    # On ne change que le défaut ; existing_server_default est volontairement omis.
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "role",
            existing_type=sa.String(length=32),
            existing_nullable=False,
            server_default=sa.text(f"'{default}'"),
        )


def upgrade() -> None:
    _normalize(_TO_VALUES)
    _set_default("merchant_owner")


def downgrade() -> None:
    _normalize(_TO_NAMES)
    _set_default("MERCHANT_OWNER")
