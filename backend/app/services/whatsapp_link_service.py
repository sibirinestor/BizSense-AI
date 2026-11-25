"""Liaison d'un numéro WhatsApp à un compte web par code à usage unique.

Le code prouve la possession du compte web, le message Meta signé prouve celle
du numéro. Un numéro simplement déclaré à l'inscription ne prouve rien.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models.finance import Transaction
from app.models.merchant import Business, User, WhatsAppIdentity
from app.models.whatsapp_link import WhatsAppLinkCode
from app.services.audit_service import record_audit
from app.services.conversation_service import SIMULATED_PHONE_NUMBER_ID, normalize_phone_number

LINK_CODE_TTL_MINUTES = 10
# Sans 0/O/1/I/L : le code peut être recopié à la main.
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 8
_LINK_COMMAND_RE = re.compile(
    rf"^\s*lier\s+([{_ALPHABET}]{{4}})[\s-]?([{_ALPHABET}]{{4}})\s*[.!]?\s*$", re.IGNORECASE
)

LINK_INVALID_MESSAGE = (
    "Ce code de liaison est invalide ou expiré. "
    "Génère un nouveau code dans BizSense, page « Assistant WhatsApp »."
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode("ascii")).hexdigest()


def parse_link_command(text: str | None) -> str | None:
    match = _LINK_COMMAND_RE.match(text or "")
    return (match.group(1) + match.group(2)).upper() if match else None


def create_link_code(db: Session, *, user: User, business: Business) -> tuple[str, datetime]:
    """Crée un code ; les codes précédents non utilisés sont invalidés."""
    db.execute(
        delete(WhatsAppLinkCode).where(
            WhatsAppLinkCode.user_id == user.id, WhatsAppLinkCode.used_at.is_(None)
        )
    )
    code = "".join(secrets.choice(_ALPHABET) for _ in range(_CODE_LENGTH))
    expires_at = _now() + timedelta(minutes=LINK_CODE_TTL_MINUTES)
    db.add(
        WhatsAppLinkCode(
            user_id=user.id,
            business_id=business.id,
            code_hash=_hash(code),
            expires_at=expires_at,
        )
    )
    db.commit()
    return f"{code[:4]}-{code[4:]}", expires_at


def redeem_link_code(db: Session, *, code: str, wa_id: str, phone_number_id: str) -> str:
    """Consomme le code et rattache le numéro. Retourne la réponse à envoyer."""
    wa_id = normalize_phone_number(wa_id)
    now = _now()
    link = db.execute(
        select(WhatsAppLinkCode).where(WhatsAppLinkCode.code_hash == _hash(code))
    ).scalar_one_or_none()
    if link is None:
        return LINK_INVALID_MESSAGE
    # Consommation atomique : deux messages concurrents ne peuvent pas réussir.
    consumed = db.execute(
        update(WhatsAppLinkCode)
        .where(
            WhatsAppLinkCode.id == link.id,
            WhatsAppLinkCode.used_at.is_(None),
            WhatsAppLinkCode.expires_at > now,
        )
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if consumed.rowcount != 1:
        db.rollback()
        return LINK_INVALID_MESSAGE

    user = db.get(User, link.user_id)
    business = db.get(Business, link.business_id)
    if user is None or business is None or not user.is_active or business.owner_user_id != user.id:
        db.rollback()
        return LINK_INVALID_MESSAGE

    identity = db.execute(
        select(WhatsAppIdentity).where(
            WhatsAppIdentity.wa_id == wa_id,
            WhatsAppIdentity.phone_number_id == phone_number_id,
        )
    ).scalar_one_or_none()
    previous_business_id = identity.business_id if identity is not None else None
    if identity is None:
        identity = WhatsAppIdentity(
            user_id=user.id,
            business_id=business.id,
            wa_id=wa_id,
            phone_number_id=phone_number_id,
            display_phone_number=wa_id,
            is_primary=True,
        )
        db.add(identity)
    else:
        identity.user_id = user.id
        identity.business_id = business.id
    db.flush()

    left_behind = 0
    if previous_business_id is not None and previous_business_id != business.id:
        left_behind = db.execute(
            select(func.count(Transaction.id)).where(
                Transaction.business_id == previous_business_id
            )
        ).scalar_one()
        record_audit(
            db,
            action="whatsapp.unlink",
            resource_type="whatsapp_identity",
            resource_id=identity.id,
            business_id=previous_business_id,
            metadata={"reason": "relinked"},
        )
    record_audit(
        db,
        action="whatsapp.link",
        resource_type="whatsapp_identity",
        resource_id=identity.id,
        business_id=business.id,
        actor=user,
    )
    db.commit()

    message = (
        f"C'est fait ✅ Ce numéro est relié à « {business.name} ».\n\n"
        "Les opérations que tu confirmes ici apparaîtront dans ton tableau de bord."
    )
    if left_behind:
        message += (
            f"\n\nÀ noter : {left_behind} opération(s) enregistrée(s) avant la liaison "
            "restent dans ton ancien espace et n'ont pas été transférées."
        )
    return message


def _real_identities(user_id: str):
    # Exclut le simulateur et les anciennes lignes sans phone_number_id.
    return select(WhatsAppIdentity).where(
        WhatsAppIdentity.user_id == user_id,
        WhatsAppIdentity.phone_number_id.is_not(None),
        WhatsAppIdentity.phone_number_id != SIMULATED_PHONE_NUMBER_ID,
    )


def list_linked_numbers(db: Session, *, user: User) -> list[str]:
    """Numéros réels reliés, masqués."""
    identities = db.execute(
        _real_identities(user.id).order_by(WhatsAppIdentity.created_at.asc())
    ).scalars()
    return [f"+{i.wa_id[:3]} ••• {i.wa_id[-3:]}" for i in identities]


def unlink_numbers(db: Session, *, user: User) -> int:
    identities = db.execute(_real_identities(user.id)).scalars().all()
    for identity in identities:
        record_audit(
            db,
            action="whatsapp.unlink",
            resource_type="whatsapp_identity",
            resource_id=identity.id,
            business_id=identity.business_id,
            actor=user,
        )
        db.delete(identity)
    db.commit()
    return len(identities)
