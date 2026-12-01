"""Service OTP commun : table verification_requests.

Additif et réversible. Aucune donnée existante modifiée. Aucun code en clair ;
seule une empreinte HMAC-SHA256 du code, liée contexte + identifiant, est stockée.
Aucune adresse e-mail/téléphone en clair ; empreintes de destination/IP.
Compatible avec données existantes.

Revision ID: 0029_verification_requests
Revises: 0028_ai_usage_costs
Create Date: 2026-12-01 00:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0029_verification_requests"
down_revision: Union[str, Sequence[str], None] = "0028_ai_usage_costs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "verification_requests"

_INDEXES = [
    ("ix_verification_requests_user_id", ["user_id"]),
    ("ix_verification_requests_user_channel_status", ["user_id", "channel", "status"]),
    ("ix_verification_requests_destination", ["destination_hash", "created_at"]),
    ("ix_verification_requests_ip", ["ip_hash", "created_at"]),
    ("ix_verification_requests_created", ["created_at"]),
    ("ix_verification_requests_expires", ["expires_at"]),
]


def _has_table(inspector, name: str) -> bool:
    return name in inspector.get_table_names()


def _has_index(inspector, table: str, index_name: str) -> bool:
    if not _has_table(inspector, table):
        return False
    return any(ix["name"] == index_name for ix in inspector.get_indexes(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_table(inspector, TABLE):
        user_id_column = sa.Column("user_id", sa.String(length=36), nullable=True)
        if _has_table(inspector, "users"):
            user_id_column = sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=True,
            )
        op.create_table(
            TABLE,
            sa.Column("id", sa.String(length=36), primary_key=True),
            user_id_column,
            sa.Column("channel", sa.String(length=16), nullable=False),
            sa.Column("purpose", sa.String(length=32), nullable=False, server_default="verify_channel"),
            sa.Column("destination_hash", sa.String(length=64), nullable=False),
            sa.Column("destination_masked", sa.String(length=64), nullable=True),
            sa.Column("ip_hash", sa.String(length=64), nullable=True),
            sa.Column("otp_hash", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("resend_available_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("channel IN ('email','whatsapp')", name="ck_verification_requests_channel"),
            sa.CheckConstraint(
                "status IN ('pending','verified','expired','locked','cancelled')",
                name="ck_verification_requests_status",
            ),
            sa.CheckConstraint("attempts >= 0", name="ck_verification_requests_attempts_nonneg"),
            sa.CheckConstraint("max_attempts >= 1", name="ck_verification_requests_max_attempts_pos"),
            sa.CheckConstraint("attempts <= max_attempts", name="ck_verification_requests_attempts_le_max"),
            sa.CheckConstraint("length(otp_hash) = 64", name="ck_verification_requests_otp_hash_len"),
            sa.CheckConstraint("length(destination_hash) = 64", name="ck_verification_requests_destination_hash_len"),
        )

    inspector = sa.inspect(bind)
    for name, columns in _INDEXES:
        if not _has_index(inspector, TABLE, name):
            op.create_index(name, TABLE, columns)
            inspector = sa.inspect(bind)
    if not _has_index(inspector, TABLE, "uq_verification_requests_active_pending"):
        op.create_index(
            "uq_verification_requests_active_pending",
            TABLE,
            ["user_id", "channel", "purpose", "destination_hash"],
            unique=True,
            postgresql_where=sa.text("status = 'pending' AND user_id IS NOT NULL"),
            sqlite_where=sa.text("status = 'pending' AND user_id IS NOT NULL"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, TABLE):
        for name, _ in _INDEXES:
            if _has_index(inspector, TABLE, name):
                op.drop_index(name, table_name=TABLE)
                inspector = sa.inspect(bind)
        if _has_index(inspector, TABLE, "uq_verification_requests_active_pending"):
            op.drop_index("uq_verification_requests_active_pending", table_name=TABLE)
        op.drop_table(TABLE)
