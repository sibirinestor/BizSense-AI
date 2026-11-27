"""Phase 1 - canonicalisation identité WhatsApp/Web, détection de conflits.

Additif et réversible (best-effort sur SQLite pour les suppressions de colonnes).
Ne fusionne aucun compte, ne réattribue aucune identité, ne supprime aucune donnée.

Revision ID: 0011_phase1_identity_canonicalization
Revises: 0010_whatsapp_webhook_events
Create Date: 2026-11-25 00:30:00
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

from app.core.phone import canonicalize_phone_number

# revision identifiers, used by Alembic.
revision: str = "0011_phase1_identity_canonicalization"
down_revision: Union[str, Sequence[str], None] = "0010_whatsapp_webhook_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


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


def _ensure_column(inspector, table: str, column: sa.Column) -> None:
    if not _has_column(inspector, table, column.name):
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(column)


def _ensure_index(inspector, table: str, name: str, columns: list[str], *, unique: bool = False) -> None:
    if not _has_index(inspector, table, name):
        try:
            op.create_index(name, table, columns, unique=unique)
        except Exception:
            # Ne pas bloquer une migration additive si l'index existe déjà sous une autre forme.
            pass


def _record_conflict(conn, *, conflict_type: str, raw_phone: str | None, phone_e164: str | None,
                     user_id: str | None = None, whatsapp_identity_id: str | None = None,
                     business_id: str | None = None, details: dict | None = None) -> None:
    conn.execute(
        sa.text(
            """
            INSERT INTO identity_phone_conflicts
            (id, conflict_type, raw_phone, phone_e164, user_id, whatsapp_identity_id, business_id,
             details_json, status, detected_at, resolved_at, resolution_note)
            VALUES
            (:id, :conflict_type, :raw_phone, :phone_e164, :user_id, :whatsapp_identity_id, :business_id,
             :details_json, 'open', :detected_at, NULL, NULL)
            """
        ),
        {
            "id": str(uuid4()),
            "conflict_type": conflict_type,
            "raw_phone": raw_phone,
            "phone_e164": phone_e164,
            "user_id": user_id,
            "whatsapp_identity_id": whatsapp_identity_id,
            "business_id": business_id,
            "details_json": json.dumps(details or {}, ensure_ascii=False, default=str),
            "detected_at": _utcnow(),
        },
    )


def _table_exists(conn, name: str) -> bool:
    return _has_table(sa.inspect(conn), name)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1) Table de conflits - additive, aucune suppression automatique.
    if not _has_table(inspector, "identity_phone_conflicts"):
        op.create_table(
            "identity_phone_conflicts",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("conflict_type", sa.String(length=64), nullable=False),
            sa.Column("raw_phone", sa.String(length=64), nullable=True),
            sa.Column("phone_e164", sa.String(length=32), nullable=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("whatsapp_identity_id", sa.String(length=36), sa.ForeignKey("whatsapp_identities.id", ondelete="SET NULL"), nullable=True),
            sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="SET NULL"), nullable=True),
            sa.Column("details_json", sa.Text(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
            sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("resolution_note", sa.Text(), nullable=True),
        )

    inspector = sa.inspect(bind)
    _ensure_index(inspector, "identity_phone_conflicts", "ix_identity_phone_conflicts_conflict_type", ["conflict_type"])
    inspector = sa.inspect(bind)
    _ensure_index(inspector, "identity_phone_conflicts", "ix_identity_phone_conflicts_phone_e164", ["phone_e164"])
    inspector = sa.inspect(bind)
    _ensure_index(inspector, "identity_phone_conflicts", "ix_identity_phone_conflicts_user_id", ["user_id"])
    inspector = sa.inspect(bind)
    _ensure_index(inspector, "identity_phone_conflicts", "ix_identity_phone_conflicts_wa_identity_id", ["whatsapp_identity_id"])
    inspector = sa.inspect(bind)
    _ensure_index(inspector, "identity_phone_conflicts", "ix_identity_phone_conflicts_business_id", ["business_id"])
    inspector = sa.inspect(bind)
    _ensure_index(inspector, "identity_phone_conflicts", "ix_identity_phone_conflicts_status", ["status"])

    # 2) Colonnes additives - users
    inspector = sa.inspect(bind)
    _ensure_column(inspector, "users", sa.Column("phone_e164", sa.String(length=32), nullable=True))
    inspector = sa.inspect(bind)
    _ensure_column(inspector, "users", sa.Column("phone_verified_at", sa.DateTime(timezone=True), nullable=True))
    inspector = sa.inspect(bind)
    _ensure_column(inspector, "users", sa.Column("phone_verification_method", sa.String(length=32), nullable=True))
    inspector = sa.inspect(bind)
    _ensure_column(inspector, "users", sa.Column("preferred_locale", sa.String(length=8), nullable=True))
    inspector = sa.inspect(bind)
    _ensure_column(inspector, "users", sa.Column("consent_accepted_at", sa.DateTime(timezone=True), nullable=True))
    inspector = sa.inspect(bind)
    _ensure_column(inspector, "users", sa.Column("consent_version", sa.String(length=64), nullable=True))

    # 3) Colonnes additives - whatsapp_identities
    inspector = sa.inspect(bind)
    _ensure_column(inspector, "whatsapp_identities", sa.Column("wa_id_e164", sa.String(length=32), nullable=True))
    inspector = sa.inspect(bind)
    _ensure_column(inspector, "whatsapp_identities", sa.Column("verification_method", sa.String(length=32), nullable=True))
    inspector = sa.inspect(bind)
    _ensure_column(inspector, "whatsapp_identities", sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))

    inspector = sa.inspect(bind)
    _ensure_index(inspector, "users", "ix_users_phone_e164", ["phone_e164"])
    inspector = sa.inspect(bind)
    _ensure_index(inspector, "whatsapp_identities", "ix_whatsapp_identities_wa_id_e164", ["wa_id_e164"])

    conn = bind

    # 4) Backfill users.phone_e164 (non destructif, ne modifie pas phone_number).
    #    Aucun compte principal n'est choisi arbitrairement: si plusieurs comptes
    #    partagent le même numéro canonique, AUCUN n'est backfillé; conflit tracé.
    if _table_exists(conn, "users"):
        rows = conn.execute(sa.text("SELECT id, phone_number, phone_e164 FROM users")).mappings().all()
        canonical_by_user: dict[str, str] = {}
        for row in rows:
            if row["phone_e164"] or not row["phone_number"]:
                continue
            canon = canonicalize_phone_number(row["phone_number"])
            if canon.is_ambiguous or not canon.e164:
                _record_conflict(
                    conn,
                    conflict_type="user_phone_ambiguous",
                    raw_phone=row["phone_number"],
                    phone_e164=None,
                    user_id=row["id"],
                    details={"reason": canon.reason, "normalized_input": canon.normalized_input},
                )
                continue
            canonical_by_user[row["id"]] = canon.e164

        groups: dict[str, list[str]] = {}
        for user_id, e164 in canonical_by_user.items():
            groups.setdefault(e164, []).append(user_id)
        for e164, user_ids in groups.items():
            if len(user_ids) > 1:
                for user_id in user_ids:
                    _record_conflict(
                        conn,
                        conflict_type="user_phone_duplicate",
                        raw_phone=None,
                        phone_e164=e164,
                        user_id=user_id,
                        details={"reason": "duplicate_e164", "other_user_ids": sorted(set(user_ids) - {user_id})},
                    )
                continue
            conn.execute(
                sa.text("UPDATE users SET phone_e164 = :e164 WHERE id = :id AND phone_e164 IS NULL"),
                {"e164": e164, "id": user_ids[0]},
            )

    # 5) Backfill whatsapp_identities.wa_id_e164
    if _table_exists(conn, "whatsapp_identities"):
        rows = conn.execute(
            sa.text(
                "SELECT id, user_id, business_id, wa_id, wa_id_e164, phone_number_id "
                "FROM whatsapp_identities"
            )
        ).mappings().all()
        canonical_by_identity: dict[str, str] = {}
        meta_by_identity: dict[str, dict] = {}
        for row in rows:
            if row["wa_id_e164"]:
                continue
            canon = canonicalize_phone_number(row["wa_id"])
            if canon.is_ambiguous or not canon.e164:
                _record_conflict(
                    conn,
                    conflict_type="whatsapp_wa_id_ambiguous",
                    raw_phone=row["wa_id"],
                    phone_e164=None,
                    user_id=row["user_id"],
                    whatsapp_identity_id=row["id"],
                    business_id=row["business_id"],
                    details={"reason": canon.reason, "normalized_input": canon.normalized_input},
                )
                continue
            canonical_by_identity[row["id"]] = canon.e164
            meta_by_identity[row["id"]] = dict(row)

        # Aucun doublon arbitraire: groupes (e164, phone_number_id) en conflit
        # complets sont laissés non backfillés et tracés individuellement.
        groups: dict[tuple[str, str | None], list[str]] = {}
        for identity_id, e164 in canonical_by_identity.items():
            groups.setdefault((e164, meta_by_identity[identity_id]["phone_number_id"]), []).append(identity_id)
        for (e164, pnid), identity_ids in groups.items():
            if len(identity_ids) > 1:
                for identity_id in identity_ids:
                    row = meta_by_identity[identity_id]
                    _record_conflict(
                        conn,
                        conflict_type="whatsapp_identity_duplicate",
                        raw_phone=row["wa_id"],
                        phone_e164=e164,
                        user_id=row["user_id"],
                        whatsapp_identity_id=identity_id,
                        business_id=row["business_id"],
                        details={
                            "reason": "duplicate_wa_id_e164_phone_number_id",
                            "phone_number_id": pnid,
                            "other_identity_ids": sorted(set(identity_ids) - {identity_id}),
                        },
                    )
                continue
            conn.execute(
                sa.text(
                    "UPDATE whatsapp_identities SET wa_id_e164 = :e164 "
                    "WHERE id = :id AND wa_id_e164 IS NULL"
                ),
                {"e164": e164, "id": identity_ids[0]},
            )

    # 6) Contraintes d'unicité: créer seulement si aucun doublon actif.
    inspector = sa.inspect(bind)

    # users.phone_e164 unique
    if _table_exists(conn, "users") and _has_column(sa.inspect(bind), "users", "phone_e164"):
        dup_users = conn.execute(
            sa.text(
                "SELECT phone_e164, COUNT(*) AS c FROM users "
                "WHERE phone_e164 IS NOT NULL GROUP BY phone_e164 HAVING COUNT(*) > 1"
            )
        ).mappings().all()
        if not dup_users and not _has_index(sa.inspect(bind), "users", "uq_users_phone_e164"):
            try:
                op.create_index("uq_users_phone_e164", "users", ["phone_e164"], unique=True)
            except Exception:
                # Conserver la migration additive: l'absence de contrainte sera signalée par les conflits.
                pass
        for dup in dup_users:
            _record_conflict(
                conn,
                conflict_type="user_phone_duplicate_constraint_skipped",
                raw_phone=None,
                phone_e164=dup["phone_e164"],
                details={"count": dup["c"], "reason": "unique_index_not_created"},
            )

    # whatsapp_identities (wa_id_e164, phone_number_id) unique.
    # Postgres autorise plusieurs NULL dans une contrainte unique; SQLite aussi.
    # On vérifie quand même les doublons non NULL sur wa_id_e164.
    if _table_exists(conn, "whatsapp_identities") and _has_column(sa.inspect(bind), "whatsapp_identities", "wa_id_e164"):
        dup_wa = conn.execute(
            sa.text(
                "SELECT wa_id_e164, phone_number_id, COUNT(*) AS c FROM whatsapp_identities "
                "WHERE wa_id_e164 IS NOT NULL GROUP BY wa_id_e164, phone_number_id HAVING COUNT(*) > 1"
            )
        ).mappings().all()
        if not dup_wa and not _has_unique(sa.inspect(bind), "whatsapp_identities", "uq_whatsapp_identity_wa_e164_phone"):
            try:
                with op.batch_alter_table("whatsapp_identities") as batch_op:
                    batch_op.create_unique_constraint(
                        "uq_whatsapp_identity_wa_e164_phone",
                        ["wa_id_e164", "phone_number_id"],
                    )
            except Exception:
                pass
        for dup in dup_wa:
            _record_conflict(
                conn,
                conflict_type="whatsapp_identity_duplicate_constraint_skipped",
                raw_phone=None,
                phone_e164=dup["wa_id_e164"],
                details={
                    "count": dup["c"],
                    "phone_number_id": dup["phone_number_id"],
                    "reason": "unique_constraint_not_created",
                },
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # Downgrade best-effort, additif en sens inverse. Ne supprime aucune donnée métier.
    if _has_unique(inspector, "whatsapp_identities", "uq_whatsapp_identity_wa_e164_phone"):
        try:
            with op.batch_alter_table("whatsapp_identities") as batch_op:
                batch_op.drop_constraint("uq_whatsapp_identity_wa_e164_phone", type_="unique")
        except Exception:
            pass
    inspector = sa.inspect(bind)
    if _has_index(inspector, "users", "uq_users_phone_e164"):
        try:
            op.drop_index("uq_users_phone_e164", table_name="users")
        except Exception:
            pass

    for table, col in [
        ("whatsapp_identities", "verified_at"),
        ("whatsapp_identities", "verification_method"),
        ("whatsapp_identities", "wa_id_e164"),
        ("users", "consent_version"),
        ("users", "consent_accepted_at"),
        ("users", "preferred_locale"),
        ("users", "phone_verification_method"),
        ("users", "phone_verified_at"),
        ("users", "phone_e164"),
    ]:
        inspector = sa.inspect(bind)
        if _has_table(inspector, table) and _has_column(inspector, table, col):
            try:
                with op.batch_alter_table(table) as batch_op:
                    batch_op.drop_column(col)
            except Exception:
                # SQLite ancien / contraintes locales: laisser la colonne; elle est additive.
                pass

    inspector = sa.inspect(bind)
    if _has_table(inspector, "identity_phone_conflicts"):
        try:
            op.drop_table("identity_phone_conflicts")
        except Exception:
            pass
