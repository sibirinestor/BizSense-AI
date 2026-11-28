"""Preuve de possession d'un numéro de téléphone (Phase 2).

Principes:
- Un numéro déclaré dans un formulaire n'est jamais réputé vérifié.
- Seule une preuve délivrée sur le numéro (WhatsApp) marque ``phone_verified_at``.
- Un code reçu dans WhatsApp n'est pas une preuve indépendante de WhatsApp :
  la méthode est enregistrée pour que les usages sensibles (récupération d'un
  compte Web existant) exigent une preuve indépendante.
- Aucun code en clair n'est stocké ni journalisé.
- Aucune fusion, aucune réattribution d'identité, aucune suppression.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.identity_verification import PhoneVerificationCode
from app.models.merchant import User
from app.services.audit_service import record_audit

PURPOSE_VERIFY_PHONE = "verify_phone"
# Connexion sans mot de passe (Web) : le code prouve la possession du numéro.
PURPOSE_LOGIN_OTP = "login"
PURPOSE_CHANGE_PHONE = "change_phone"
CHANNEL_WHATSAPP = "whatsapp"

# Méthodes issues du canal WhatsApp. Elles prouvent la possession du numéro par
# le canal WhatsApp, pas l'indépendance vis-à-vis de ce canal.
METHOD_WHATSAPP_OTP = "whatsapp_otp"
METHOD_WHATSAPP_META = "whatsapp_meta"
METHOD_WHATSAPP_LINK = "whatsapp_link_code"
WHATSAPP_PROOF_METHODS = frozenset(
    {METHOD_WHATSAPP_OTP, METHOD_WHATSAPP_META, METHOD_WHATSAPP_LINK}
)

_CODE_RE = re.compile(r"^\d{6}$")
GENERIC_INVALID_MESSAGE = "Code de vérification invalide ou expiré."


class PhoneVerificationError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class IssuedCode:
    code: str
    expires_at: datetime


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def normalize_code(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _hash_code(code: str) -> str:
    """Empreinte HMAC-SHA256 : le code ne peut pas être retrouvé depuis la base."""
    settings = get_settings()
    key = (settings.auth_secret_key or "").encode("utf-8")
    return hmac.new(key, normalize_code(code).encode("utf-8"), hashlib.sha256).hexdigest()


def _mask(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = "".join(ch for ch in phone if ch.isdigit())
    return f"***{digits[-3:]}" if len(digits) >= 3 else None


def has_proven_phone(user: User) -> bool:
    """Vrai uniquement si ce numéro précis a été prouvé.

    La preuve est liée au numéro prouvé (``phone_verified_e164``) : changer de
    numéro ne transfère jamais une preuve existante.
    """
    if not user.phone_e164 or user.phone_verified_at is None:
        return False
    if user.phone_verified_e164 != user.phone_e164:
        return False
    return user.phone_verification_method in WHATSAPP_PROOF_METHODS


def mark_whatsapp_possession(
    db: Session,
    *,
    user: User,
    phone_e164: str | None,
    method: str,
    now: datetime | None = None,
) -> bool:
    """Enregistre une preuve issue du canal WhatsApp, sans jamais l'inventer.

    Refuse si le numéro prouvé ne correspond pas au numéro canonique du compte :
    une preuve sur un autre numéro ne doit jamais valider ce compte.
    """
    if method not in WHATSAPP_PROOF_METHODS or not phone_e164:
        return False
    if not user.phone_e164 or user.phone_e164 != phone_e164:
        return False
    if user.phone_verified_at is not None:
        # Ne jamais remplacer une preuve existante par une méthode plus faible.
        return False
    now_dt = now or utcnow()
    user.phone_verified_at = now_dt
    user.phone_verification_method = method
    user.phone_verified_e164 = phone_e164
    db.flush()
    return True


def _ensure_verifiable_phone(user: User) -> str:
    if not user.phone_e164:
        raise PhoneVerificationError(
            "Aucun numéro canonique à vérifier. Ajoutez un numéro valide à votre compte.",
            status_code=400,
        )
    return user.phone_e164


def issue_code(
    db: Session,
    *,
    user: User,
    purpose: str = PURPOSE_VERIFY_PHONE,
    channel: str = CHANNEL_WHATSAPP,
    now: datetime | None = None,
    target_phone_e164: str | None = None,
) -> IssuedCode:
    """Émet un code à usage unique, après contrôle de débit côté base.

    ``target_phone_e164`` permet de prouver un **nouveau** numéro (changement
    de numéro) : le code est alors lié à ce numéro et ne peut jamais valider un
    autre numéro que celui pour lequel il a été envoyé.
    """
    phone_e164 = target_phone_e164 or _ensure_verifiable_phone(user)
    settings = get_settings()
    now_dt = now or utcnow()

    last = db.execute(
        select(PhoneVerificationCode)
        .where(
            PhoneVerificationCode.user_id == user.id,
            PhoneVerificationCode.purpose == purpose,
        )
        .order_by(PhoneVerificationCode.created_at.desc())
    ).scalars().first()
    if last is not None:
        last_created = _as_utc(last.created_at)
        cooldown = timedelta(seconds=int(settings.phone_verification_resend_cooldown_seconds))
        if last_created is not None and now_dt - last_created < cooldown:
            raise PhoneVerificationError(
                "Un code a déjà été envoyé récemment. Patientez avant de redemander.",
                status_code=429,
            )

    hour_ago = now_dt - timedelta(hours=1)
    sent_last_hour = db.execute(
        select(func.count(PhoneVerificationCode.id)).where(
            PhoneVerificationCode.user_id == user.id,
            PhoneVerificationCode.created_at >= hour_ago,
        )
    ).scalar_one()
    if int(sent_last_hour or 0) >= int(settings.phone_verification_max_per_hour):
        raise PhoneVerificationError(
            "Trop de demandes de vérification. Réessayez plus tard.",
            status_code=429,
        )

    # Un seul code actif : les précédents non utilisés sont invalidés.
    db.execute(
        update(PhoneVerificationCode)
        .where(
            PhoneVerificationCode.user_id == user.id,
            PhoneVerificationCode.purpose == purpose,
            PhoneVerificationCode.used_at.is_(None),
        )
        .values(used_at=now_dt)
        .execution_options(synchronize_session=False)
    )

    raw_code = f"{secrets.randbelow(10**6):06d}"
    expires_at = now_dt + timedelta(minutes=int(settings.phone_verification_code_ttl_minutes))
    db.add(
        PhoneVerificationCode(
            user_id=user.id,
            phone_e164=phone_e164,
            purpose=purpose,
            channel=channel,
            code_hash=_hash_code(raw_code),
            max_attempts=int(settings.phone_verification_max_attempts),
            expires_at=expires_at,
            created_at=now_dt,
        )
    )
    db.flush()
    record_audit(
        db,
        action="phone.verification.requested",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        metadata={"purpose": purpose, "channel": channel, "phone": _mask(phone_e164)},
    )
    db.flush()
    return IssuedCode(code=raw_code, expires_at=expires_at)


def consume_code(
    db: Session,
    *,
    user: User,
    code: str,
    purpose: str = PURPOSE_VERIFY_PHONE,
    now: datetime | None = None,
    expected_phone_e164: str | None = None,
    mark_verified: bool = True,
) -> str:
    """Vérifie et consomme le code, puis marque le numéro comme prouvé.

    Tous les échecs renvoient le même message : le serveur ne révèle jamais si
    le code existe, s'il est expiré ou s'il appartient à un autre numéro.

    Retourne le numéro prouvé. ``mark_verified=False`` sert aux usages où la
    preuve est consommée mais appliquée par l'appelant (changement de numéro).
    """
    expected_phone = expected_phone_e164 or user.phone_e164
    normalized = normalize_code(code)
    if not _CODE_RE.match(normalized):
        raise PhoneVerificationError(GENERIC_INVALID_MESSAGE, status_code=400)

    now_dt = now or utcnow()
    row = db.execute(
        select(PhoneVerificationCode)
        .where(
            PhoneVerificationCode.user_id == user.id,
            PhoneVerificationCode.purpose == purpose,
            PhoneVerificationCode.used_at.is_(None),
        )
        .order_by(PhoneVerificationCode.created_at.desc())
    ).scalars().first()
    if row is None:
        raise PhoneVerificationError(GENERIC_INVALID_MESSAGE, status_code=400)

    expires_at = _as_utc(row.expires_at)
    if expires_at is None or expires_at <= now_dt:
        row.used_at = now_dt
        db.flush()
        raise PhoneVerificationError(GENERIC_INVALID_MESSAGE, status_code=400)

    if not expected_phone or row.phone_e164 != expected_phone:
        row.used_at = now_dt
        db.flush()
        raise PhoneVerificationError(GENERIC_INVALID_MESSAGE, status_code=400)

    # Incrément conditionnel : impossible de dépasser le plafond de tentatives,
    # même avec des requêtes concurrentes.
    attempt = db.execute(
        update(PhoneVerificationCode)
        .where(
            PhoneVerificationCode.id == row.id,
            PhoneVerificationCode.used_at.is_(None),
            PhoneVerificationCode.attempts < PhoneVerificationCode.max_attempts,
        )
        .values(attempts=PhoneVerificationCode.attempts + 1)
        .execution_options(synchronize_session=False)
    )
    if attempt.rowcount != 1:
        raise PhoneVerificationError(
            "Trop de tentatives. Demandez un nouveau code.", status_code=429
        )
    db.flush()

    if not hmac.compare_digest(row.code_hash, _hash_code(normalized)):
        raise PhoneVerificationError(GENERIC_INVALID_MESSAGE, status_code=400)

    consumed = db.execute(
        update(PhoneVerificationCode)
        .where(
            PhoneVerificationCode.id == row.id,
            PhoneVerificationCode.used_at.is_(None),
        )
        .values(used_at=now_dt)
        .execution_options(synchronize_session=False)
    )
    if consumed.rowcount != 1:
        raise PhoneVerificationError(GENERIC_INVALID_MESSAGE, status_code=400)

    if mark_verified:
        user.phone_verified_at = now_dt
        user.phone_verification_method = METHOD_WHATSAPP_OTP
        user.phone_verified_e164 = expected_phone
        db.flush()
    record_audit(
        db,
        action="phone.verified",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        metadata={
            "method": METHOD_WHATSAPP_OTP,
            "purpose": purpose,
            "phone": _mask(expected_phone),
        },
    )
    db.flush()
    return expected_phone


def build_verification_message(code: str, ttl_minutes: int) -> str:
    """Message WhatsApp ; ne contient aucune donnée financière."""
    return (
        f"BizSense : votre code de vérification est {code}. "
        f"Il expire dans {ttl_minutes} minutes. "
        "Ne le partagez avec personne, même pas avec un agent BizSense."
    )
