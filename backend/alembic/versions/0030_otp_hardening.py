"""Durcissement OTP : changements de canal en deux phases + contraintes.

Additive et réversible. Aucune donnée existante n'est supprimée :
- ``users.pending_email`` / ``users.pending_phone`` conservent la nouvelle
  destination tant qu'elle n'a pas prouvé sa possession ; l'ancienne reste
  active et vérifiée entre-temps.
- Contraintes de cohérence purpose/canal, plafonds et ordre temporel.
- Compteur de rate limiting strictement positif.

Revision ID: 0030_otp_hardening
Revises: 0029_verification_requests
Create Date: 2026-12-01 01:00:00
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0030_otp_hardening"
down_revision: Union[str, Sequence[str], None] = "0029_verification_requests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

VERIFICATION_TABLE = "verification_requests"
VERIFICATION_CHECKS = [
    (
        "ck_verification_requests_purpose",
        "purpose IN ('verify_channel','login','change_email','change_phone')",
    ),
    (
        "ck_verification_requests_purpose_channel",
        "(purpose <> 'change_email' OR channel = 'email') AND "
        "(purpose <> 'change_phone' OR channel = 'whatsapp')",
    ),
    (
        "ck_verification_requests_max_attempts_cap",
        "max_attempts BETWEEN 1 AND 5",
    ),
    (
        "ck_verification_requests_expiry_order",
        "expires_at > created_at",
    ),
    (
        "ck_verification_requests_sent_order",
        "last_sent_at >= created_at",
    ),
    (
        "ck_verification_requests_resend_order",
        "resend_available_at >= last_sent_at",
    ),
]


def _has_column(inspector, table: str, column: str) -> bool:
    if table not in inspector.get_table_names():
        return False
    return any(col["name"] == column for col in inspector.get_columns(table))


def _has_check(inspector, table: str, name: str) -> bool:
    if table not in inspector.get_table_names():
        return False
    return any(
        (constraint.get("name") or "") == name
        for constraint in inspector.get_check_constraints(table)
    )


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if "users" in inspector.get_table_names():
        if not _has_column(inspector, "users", "pending_email"):
            op.add_column("users", sa.Column("pending_email", sa.String(length=255), nullable=True))
        if not _has_column(inspector, "users", "pending_phone"):
            op.add_column("users", sa.Column("pending_phone", sa.String(length=32), nullable=True))

    inspector = sa.inspect(bind)
    existing_checks = {
        (constraint.get("name") or "")
        for constraint in inspector.get_check_constraints(VERIFICATION_TABLE)
    } if VERIFICATION_TABLE in inspector.get_table_names() else set()
    with op.batch_alter_table(VERIFICATION_TABLE) as batch:
        for name, condition in VERIFICATION_CHECKS:
            if name not in existing_checks:
                batch.create_check_constraint(name, condition)

    inspector = sa.inspect(bind)
    if "rate_limit_counters" in inspector.get_table_names():
        existing_checks = {
            (constraint.get("name") or "")
            for constraint in inspector.get_check_constraints("rate_limit_counters")
        }
        if "ck_rate_limit_counters_count_nonneg" not in existing_checks:
            with op.batch_alter_table("rate_limit_counters") as batch:
                batch.create_check_constraint(
                    "ck_rate_limit_counters_count_nonneg", "count >= 0"
                )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if "rate_limit_counters" in inspector.get_table_names():
        existing_checks = {
            (constraint.get("name") or "")
            for constraint in inspector.get_check_constraints("rate_limit_counters")
        }
        if "ck_rate_limit_counters_count_nonneg" in existing_checks:
            with op.batch_alter_table("rate_limit_counters") as batch:
                batch.drop_constraint("ck_rate_limit_counters_count_nonneg", type_="check")

    if VERIFICATION_TABLE in inspector.get_table_names():
        existing_checks = {
            (constraint.get("name") or "")
            for constraint in inspector.get_check_constraints(VERIFICATION_TABLE)
        }
        with op.batch_alter_table(VERIFICATION_TABLE) as batch:
            for name, _ in reversed(VERIFICATION_CHECKS):
                if name in existing_checks:
                    batch.drop_constraint(name, type_="check")

    inspector = sa.inspect(bind)
    if "users" in inspector.get_table_names():
        if _has_column(inspector, "users", "pending_phone"):
            op.drop_column("users", "pending_phone")
        if _has_column(inspector, "users", "pending_email"):
            op.drop_column("users", "pending_email")
