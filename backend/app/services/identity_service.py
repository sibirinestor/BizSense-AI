"""Services d'identité Phase 1 - canonicalisation, détection de conflits.

Règles:
- Ne jamais fusionner automatiquement des comptes.
- Ne jamais réattribuer une WhatsAppIdentity sans preuve contrôlée.
- Ne jamais associer automatiquement un numéro WA à un compte Web sur simple correspondance.
- Détecter et enregistrer les conflits; ne pas supprimer de données.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.phone import (
    canonicalize_phone_number,
    legacy_normalize_phone_number,
    phone_lookup_candidates,
)
from app.models.merchant import IdentityPhoneConflict, User, WhatsAppIdentity


@dataclass(frozen=True)
class IdentityConflict:
    conflict_type: str
    raw_phone: str | None
    phone_e164: str | None
    user_id: str | None = None
    whatsapp_identity_id: str | None = None
    business_id: str | None = None
    details: dict[str, Any] | None = None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def record_identity_conflict(db: Session, conflict: IdentityConflict) -> IdentityPhoneConflict:
    row = IdentityPhoneConflict(
        conflict_type=conflict.conflict_type,
        raw_phone=(conflict.raw_phone[:64] if conflict.raw_phone else None),
        phone_e164=conflict.phone_e164,
        user_id=conflict.user_id,
        whatsapp_identity_id=conflict.whatsapp_identity_id,
        business_id=conflict.business_id,
        details_json=json.dumps(conflict.details or {}, ensure_ascii=False, default=str),
        status="open",
        detected_at=utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def canonicalize_wa_id(raw: str | None) -> tuple[str, str | None, bool]:
    """Retourne (legacy_normalized, e164_or_none, ambiguous)."""
    legacy = legacy_normalize_phone_number(raw)
    canon = canonicalize_phone_number(raw)
    return legacy, canon.e164, (canon.is_ambiguous or not canon.e164)


def find_identity_by_wa(
    db: Session,
    *,
    wa_id: str,
    phone_number_id: str | None,
) -> WhatsAppIdentity | None:
    legacy, e164, ambiguous = canonicalize_wa_id(wa_id)
    # 1) Correspondance exacte legacy sur wa_id (comportement historique)
    stmt = select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == legacy)
    if phone_number_id:
        stmt = stmt.where(WhatsAppIdentity.phone_number_id == phone_number_id)
    identity = db.execute(stmt.order_by(WhatsAppIdentity.created_at.desc())).scalars().first()
    if identity is not None:
        return identity

    # 2) Correspondance par e164 si clair
    if e164:
        stmt2 = select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id_e164 == e164)
        if phone_number_id:
            stmt2 = stmt2.where(WhatsAppIdentity.phone_number_id == phone_number_id)
        identity = db.execute(stmt2.order_by(WhatsAppIdentity.created_at.desc())).scalars().first()
        if identity is not None:
            return identity

    # 3) Adoption legacy: ancienne identité sans phone_number_id, même logique prudente qu'avant.
    if phone_number_id:
        candidates = phone_lookup_candidates(wa_id)
        identity = db.execute(
            select(WhatsAppIdentity)
            .join(User, User.id == WhatsAppIdentity.user_id)
            .where(
                WhatsAppIdentity.wa_id.in_(candidates),
                WhatsAppIdentity.phone_number_id.is_(None),
                User.hashed_password.is_(None),
            )
            .order_by(WhatsAppIdentity.created_at.asc())
        ).scalars().first()
        if identity is not None:
            return identity
        if e164:
            identity = db.execute(
                select(WhatsAppIdentity)
                .join(User, User.id == WhatsAppIdentity.user_id)
                .where(
                    WhatsAppIdentity.wa_id_e164 == e164,
                    WhatsAppIdentity.phone_number_id.is_(None),
                    User.hashed_password.is_(None),
                )
                .order_by(WhatsAppIdentity.created_at.asc())
            ).scalars().first()
            if identity is not None:
                return identity
    return None


def find_user_by_canonical_phone(db: Session, raw: str | None) -> User | None:
    """Lookup prudent: ne retourne un user que pour un E.164 clair."""
    _legacy, e164, ambiguous = canonicalize_wa_id(raw)
    if ambiguous or not e164:
        return None
    return db.execute(select(User).where(User.phone_e164 == e164)).scalar_one_or_none()


def ensure_user_phone_e164(db: Session, user: User, raw: str | None) -> str | None:
    if not raw:
        return user.phone_e164
    canon = canonicalize_phone_number(raw)
    if canon.is_ambiguous or not canon.e164:
        record_identity_conflict(
            db,
            IdentityConflict(
                conflict_type="user_phone_ambiguous",
                raw_phone=raw,
                phone_e164=None,
                user_id=user.id,
                details={"reason": canon.reason, "source": "ensure_user_phone_e164"},
            ),
        )
        return user.phone_e164
    if user.phone_e164 and user.phone_e164 != canon.e164:
        record_identity_conflict(
            db,
            IdentityConflict(
                conflict_type="user_phone_mismatch",
                raw_phone=raw,
                phone_e164=canon.e164,
                user_id=user.id,
                details={"existing_phone_e164": user.phone_e164, "reason": canon.reason},
            ),
        )
        return user.phone_e164
    existing = db.execute(
        select(User).where(User.phone_e164 == canon.e164, User.id != user.id)
    ).scalar_one_or_none()
    if existing is not None:
        record_identity_conflict(
            db,
            IdentityConflict(
                conflict_type="user_phone_duplicate",
                raw_phone=raw,
                phone_e164=canon.e164,
                user_id=user.id,
                details={"existing_user_id": existing.id, "reason": "duplicate_e164"},
            ),
        )
        return user.phone_e164
    if not user.phone_e164:
        user.phone_e164 = canon.e164
        db.flush()
    return user.phone_e164


def ensure_identity_e164(db: Session, identity: WhatsAppIdentity, raw: str | None = None) -> str | None:
    raw_value = raw or identity.wa_id
    canon = canonicalize_phone_number(raw_value)
    if canon.is_ambiguous or not canon.e164:
        record_identity_conflict(
            db,
            IdentityConflict(
                conflict_type="whatsapp_wa_id_ambiguous",
                raw_phone=raw_value,
                phone_e164=None,
                user_id=identity.user_id,
                whatsapp_identity_id=identity.id,
                business_id=identity.business_id,
                details={"reason": canon.reason},
            ),
        )
        return identity.wa_id_e164
    if identity.wa_id_e164 and identity.wa_id_e164 != canon.e164:
        record_identity_conflict(
            db,
            IdentityConflict(
                conflict_type="whatsapp_wa_id_mismatch",
                raw_phone=raw_value,
                phone_e164=canon.e164,
                user_id=identity.user_id,
                whatsapp_identity_id=identity.id,
                business_id=identity.business_id,
                details={"existing_wa_id_e164": identity.wa_id_e164},
            ),
        )
        return identity.wa_id_e164
    # Check duplicate (wa_id_e164, phone_number_id)
    q = select(WhatsAppIdentity).where(
        WhatsAppIdentity.wa_id_e164 == canon.e164,
        WhatsAppIdentity.id != identity.id,
    )
    if identity.phone_number_id is None:
        q = q.where(WhatsAppIdentity.phone_number_id.is_(None))
    else:
        q = q.where(WhatsAppIdentity.phone_number_id == identity.phone_number_id)
    existing = db.execute(q).scalar_one_or_none()
    if existing is not None:
        record_identity_conflict(
            db,
            IdentityConflict(
                conflict_type="whatsapp_identity_duplicate",
                raw_phone=raw_value,
                phone_e164=canon.e164,
                user_id=identity.user_id,
                whatsapp_identity_id=identity.id,
                business_id=identity.business_id,
                details={
                    "existing_identity_id": existing.id,
                    "existing_user_id": existing.user_id,
                    "phone_number_id": identity.phone_number_id,
                },
            ),
        )
        return identity.wa_id_e164
    if not identity.wa_id_e164:
        identity.wa_id_e164 = canon.e164
        db.flush()
    return identity.wa_id_e164
