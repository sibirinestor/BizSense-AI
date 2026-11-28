"""Liens d'accès personnels à la page de première connexion Web.

Un lien est émis automatiquement à la création d'un compte WhatsApp-first,
reste valable 15 minutes et n'est utilisable qu'une seule fois. Seule son
empreinte SHA-256 est stockée.

Un lien ne donne **jamais** de session : il ouvre la page de connexion et
provoque l'envoi d'un code OTP. Sans ce code, aucune session n'est créée.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import secrets
from urllib.parse import quote

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.merchant import Business, User
from app.models.onboarding import WhatsAppAccessLink
from app.services.audit_service import record_audit

ACCESS_LINK_TTL_MINUTES = 15
ACCESS_LINK_TOKEN_BYTES = 32
ACCESS_LINK_PURPOSE_FIRST_LOGIN = "first_login"
ACCESS_LINK_SOURCE_WHATSAPP_ONBOARDING = "whatsapp_onboarding"

GENERIC_INVALID_LINK_MESSAGE = "Lien d'accès invalide ou expiré."


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def hash_access_token(token: str) -> str:
    """Empreinte SHA-256 : le jeton en clair n'est jamais stocké."""
    return hashlib.sha256((token or "").strip().encode("utf-8")).hexdigest()


class AccessLinkError(ValueError):
    def __init__(self, message: str = GENERIC_INVALID_LINK_MESSAGE) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class IssuedAccessLink:
    token: str
    expires_at: datetime
    url: str
    business_id: str


@dataclass(frozen=True)
class AccessLinkTarget:
    user: User
    business: Business
    phone_e164: str


def build_access_url(token: str) -> str:
    """URL frontend avec le jeton dans le fragment.

    Le fragment n'est ni envoyé au serveur HTTP ni transmis dans l'en-tête
    ``Referer`` : le jeton ne fuit donc pas par les journaux d'accès.
    """
    base = (get_settings().frontend_app_url or "").strip().rstrip("/")
    if not base:
        return ""
    return f"{base}/#acces={quote(token, safe='')}"


def issue_access_link(
    db: Session,
    *,
    user: User,
    business: Business,
    now: datetime | None = None,
    purpose: str = ACCESS_LINK_PURPOSE_FIRST_LOGIN,
    source: str = ACCESS_LINK_SOURCE_WHATSAPP_ONBOARDING,
) -> IssuedAccessLink:
    """Émet un lien unique et invalide les liens précédents non utilisés."""
    if business.owner_user_id != user.id:
        raise AccessLinkError("Commerce introuvable.")

    now_dt = now or utcnow()
    # Un seul lien actif à la fois : un ancien message ne doit pas rester valable.
    db.execute(
        delete(WhatsAppAccessLink).where(
            WhatsAppAccessLink.user_id == user.id,
            WhatsAppAccessLink.used_at.is_(None),
        )
    )

    token = secrets.token_urlsafe(ACCESS_LINK_TOKEN_BYTES)
    expires_at = now_dt + timedelta(minutes=ACCESS_LINK_TTL_MINUTES)
    db.add(
        WhatsAppAccessLink(
            user_id=user.id,
            business_id=business.id,
            token_hash=hash_access_token(token),
            purpose=purpose,
            source=source,
            expires_at=expires_at,
            created_at=now_dt,
        )
    )
    db.flush()
    record_audit(
        db,
        action="onboarding.access_link.issued",
        resource_type="user",
        resource_id=user.id,
        business_id=business.id,
        actor=user,
        metadata={"purpose": purpose, "ttl_seconds": ACCESS_LINK_TTL_MINUTES * 60},
    )
    db.flush()
    return IssuedAccessLink(
        token=token,
        expires_at=expires_at,
        url=build_access_url(token),
        business_id=business.id,
    )


def exchange_access_link(
    db: Session, *, token: str, now: datetime | None = None
) -> AccessLinkTarget:
    """Consomme le lien, une seule fois, et retourne son destinataire.

    Aucune session n'est créée ici : l'appelant doit encore exiger un code OTP.
    """
    cleaned = (token or "").strip()
    if len(cleaned) < 16 or len(cleaned) > 256:
        raise AccessLinkError()

    now_dt = now or utcnow()
    token_hash = hash_access_token(cleaned)
    row = db.execute(
        select(WhatsAppAccessLink).where(
            WhatsAppAccessLink.token_hash == token_hash,
            WhatsAppAccessLink.used_at.is_(None),
        )
    ).scalar_one_or_none()
    if row is None:
        raise AccessLinkError()

    expires_at = _as_utc(row.expires_at)
    if expires_at is None or expires_at <= now_dt:
        raise AccessLinkError()

    user = db.get(User, row.user_id)
    business = db.get(Business, row.business_id)
    if (
        user is None
        or business is None
        or not user.is_active
        or business.owner_user_id != user.id
        or not user.phone_e164
    ):
        raise AccessLinkError()

    # Consommation atomique : deux échanges concurrents ne peuvent pas réussir.
    consumed = db.execute(
        update(WhatsAppAccessLink)
        .where(
            WhatsAppAccessLink.id == row.id,
            WhatsAppAccessLink.used_at.is_(None),
            WhatsAppAccessLink.expires_at > now_dt,
        )
        .values(used_at=now_dt)
        .execution_options(synchronize_session=False)
    )
    if consumed.rowcount != 1:
        raise AccessLinkError()

    record_audit(
        db,
        action="onboarding.access_link.exchanged",
        resource_type="user",
        resource_id=user.id,
        business_id=business.id,
        actor=user,
        metadata={"purpose": row.purpose},
    )
    db.flush()
    return AccessLinkTarget(user=user, business=business, phone_e164=user.phone_e164)
