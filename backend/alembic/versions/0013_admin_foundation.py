"""Phase B — fondations de l’espace administration.

Additif et réversible : version de jeton admin, paramètres plateforme non
secrets et overrides de permissions administratives. Aucune donnée métier
n’est réécrite, aucun compte n’est fusionné ou supprimé.

Revision ID: 0013_admin_foundation
Revises: 0012_phase2_phone_verification
Create Date: 2026-11-25 22:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013_admin_foundation"
down_revision: Union[str, Sequence[str], None] = "0012_phase2_phone_verification"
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


def _has_unique(inspector, table: str, name: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(
        u.get("name") == name for u in inspector.get_unique_constraints(table)
    )


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_column(inspector, "users", "admin_token_version"):
        op.add_column(
            "users",
            sa.Column(
                "admin_token_version",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
        )

    inspector = sa.inspect(bind)
    if not _has_table(inspector, "platform_settings"):
        op.create_table(
            "platform_settings",
            sa.Column("key", sa.String(length=64), primary_key=True),
            sa.Column("value_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column(
                "updated_by_user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )

    inspector = sa.inspect(bind)
    if not _has_table(inspector, "role_permission_overrides"):
        op.create_table(
            "role_permission_overrides",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("role", sa.String(length=32), nullable=False),
            sa.Column("permission", sa.String(length=64), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column(
                "updated_by_user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )

    inspector = sa.inspect(bind)
    if not _has_index(inspector, "role_permission_overrides", "ix_role_permission_overrides_role"):
        op.create_index(
            "ix_role_permission_overrides_role",
            "role_permission_overrides",
            ["role"],
        )
    inspector = sa.inspect(bind)
    if not _has_index(
        inspector, "role_permission_overrides", "ix_role_permission_overrides_permission"
    ):
        op.create_index(
            "ix_role_permission_overrides_permission",
            "role_permission_overrides",
            ["permission"],
        )
    inspector = sa.inspect(bind)
    if not _has_unique(inspector, "role_permission_overrides", "uq_role_permission_override"):
        # SQLite ne supporte pas ALTER TABLE ADD CONSTRAINT. Le mode batch
        # recrée la table (copie + déplacement) en conservant les lignes, les
        # index et la clé étrangère ; PostgreSQL garde un simple ALTER.
        with op.batch_alter_table("role_permission_overrides") as batch_op:
            batch_op.create_unique_constraint(
                "uq_role_permission_override",
                ["role", "permission"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _has_table(inspector, "role_permission_overrides"):
        op.drop_table("role_permission_overrides")
    inspector = sa.inspect(bind)
    if _has_table(inspector, "platform_settings"):
        op.drop_table("platform_settings")
    inspector = sa.inspect(bind)
    if _has_column(inspector, "users", "admin_token_version"):
        op.drop_column("users", "admin_token_version")
