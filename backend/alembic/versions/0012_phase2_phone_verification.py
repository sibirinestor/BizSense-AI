"""Phase 2 - preuve de possession du numéro (codes à usage unique).

Additif et réversible. Aucune donnée métier réécrite, aucun compte fusionné.
Seule l'empreinte HMAC des codes est stockée.

Revision ID: 0012_phase2_phone_verification
Revises: 0011_phase1_identity_canonicalization
Create Date: 2026-11-25 21:10:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0012_phase2_phone_verification"
down_revision: Union[str, Sequence[str], None] = "0011_phase1_identity_canonicalization"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_index(inspector, table: str, index_name: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(ix["name"] == index_name for ix in inspector.get_indexes(table))


def _has_column(inspector, table: str, column: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(c["name"] == column for c in inspector.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # Le numéro effectivement prouvé est mémorisé : une preuve ne vaut que pour
    # ce numéro précis et ne se transfère jamais à un numéro modifié ensuite.
    if not _has_column(inspector, "users", "phone_verified_e164"):
        op.add_column("users", sa.Column("phone_verified_e164", sa.String(length=32), nullable=True))

    inspector = sa.inspect(bind)
    if not _has_table(inspector, "phone_verification_codes"):
        op.create_table(
            "phone_verification_codes",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("phone_e164", sa.String(length=32), nullable=False),
            sa.Column("purpose", sa.String(length=32), nullable=False, server_default="verify_phone"),
            sa.Column("channel", sa.String(length=16), nullable=False, server_default="whatsapp"),
            sa.Column("code_hash", sa.String(length=64), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    inspector = sa.inspect(bind)
    if not _has_index(inspector, "phone_verification_codes", "ix_phone_verification_codes_user_id"):
        op.create_index(
            "ix_phone_verification_codes_user_id",
            "phone_verification_codes",
            ["user_id"],
        )
    inspector = sa.inspect(bind)
    if not _has_index(
        inspector, "phone_verification_codes", "ix_phone_verification_codes_user_purpose"
    ):
        op.create_index(
            "ix_phone_verification_codes_user_purpose",
            "phone_verification_codes",
            ["user_id", "purpose"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, "phone_verification_codes"):
        op.drop_table("phone_verification_codes")
    inspector = sa.inspect(bind)
    if _has_column(inspector, "users", "phone_verified_e164"):
        op.drop_column("users", "phone_verified_e164")
