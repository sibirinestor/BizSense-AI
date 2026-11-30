"""Création d'un compte marchand, partagée entre le Web et WhatsApp.

Un seul chemin crée le ``User`` et le ``Business`` : l'inscription Web et
l'inscription WhatsApp-first ne peuvent donc pas diverger sur les règles
d'identité, de consentement ou d'audit.

Principes:
- Aucune fusion ni rattachement : un numéro déjà utilisé est refusé.
- Un compte n'est créé qu'avec un consentement explicite déjà recueilli.
- Aucune donnée prouvée n'est inventée (``is_verified`` reste piloté par
  l'appelant, jamais par le simple fait d'avoir fourni un numéro).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
import unicodedata
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.consent import CONSENT_VERSION
from app.core.phone import canonicalize_phone_number
from app.models.enums import UserRole
from app.models.merchant import Business, User
from app.services.audit_service import record_audit

# Message unique pour tous les conflits d'identité : ne révèle jamais si c'est
# l'e-mail ou le numéro qui est déjà utilisé (énumération de comptes).
ACCOUNT_EXISTS_MESSAGE = (
    "Un compte existe déjà avec ces informations. Connectez-vous ou utilisez "
    "la récupération de compte."
)
PHONE_UNRECOGNIZED_MESSAGE = (
    "Numéro de téléphone ambigu ou non reconnu. Utilisez le format international "
    "(ex. +228 90 00 00 00)."
)
CONSENT_REQUIRED_MESSAGE = (
    "Vous devez accepter les conditions d'utilisation et la politique de "
    "confidentialité."
)

DISPLAY_NAME_MAX_LENGTH = 120
BUSINESS_NAME_MAX_LENGTH = 160
SECTOR_MAX_LENGTH = 64
CITY_MAX_LENGTH = 120

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_HAS_LETTER_RE = re.compile(r"[^\W\d_]")


class SignupError(ValueError):
    """Erreur d'inscription destinée à l'appelant (API ou WhatsApp)."""

    def __init__(self, message: str, *, status_code: int = 400, code: str = "invalid_signup") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class AccountAlreadyExists(SignupError):
    def __init__(self, code: str = "account_exists") -> None:
        super().__init__(ACCOUNT_EXISTS_MESSAGE, status_code=409, code=code)


@dataclass(frozen=True)
class CreatedMerchant:
    user: User
    business: Business


def _clean_text(value: str | None, *, max_length: int) -> str:
    if value is None:
        return ""
    text = re.sub(r"\s+", " ", value).strip()
    if _CONTROL_CHARS_RE.search(text):
        raise SignupError("Ce texte contient des caractères non autorisés.")
    if len(text) > max_length:
        raise SignupError(f"Ce texte ne doit pas dépasser {max_length} caractères.")
    return text


def normalize_sector_key(value: str | None) -> str:
    """Forme comparable d'un secteur (sans accents ni casse)."""
    folded = unicodedata.normalize("NFKD", value or "")
    ascii_text = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", ascii_text.lower())


def validate_business_name(value: str | None) -> str:
    text = _clean_text(value, max_length=BUSINESS_NAME_MAX_LENGTH)
    if len(text) < 2:
        raise SignupError("Le nom du commerce doit contenir au moins 2 caractères.")
    if not _HAS_LETTER_RE.search(text):
        raise SignupError("Le nom du commerce doit contenir au moins une lettre.")
    return text


def validate_sector(value: str | None) -> str | None:
    text = _clean_text(value, max_length=SECTOR_MAX_LENGTH)
    if not text:
        return None
    if len(text) < 2 or not _HAS_LETTER_RE.search(text):
        raise SignupError("Le secteur d'activité doit contenir au moins deux lettres.")
    return text


def validate_city(value: str | None) -> str | None:
    text = _clean_text(value, max_length=CITY_MAX_LENGTH)
    if not text:
        return None
    if len(text) < 2 or not _HAS_LETTER_RE.search(text):
        raise SignupError("La ville doit contenir au moins deux lettres.")
    return text


def validate_display_name(value: str | None) -> str | None:
    text = _clean_text(value, max_length=DISPLAY_NAME_MAX_LENGTH)
    return text or None


def canonical_phone_or_raise(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    canon = canonicalize_phone_number(raw)
    if canon.is_ambiguous or not canon.e164:
        raise SignupError(PHONE_UNRECOGNIZED_MESSAGE, code="phone_unrecognized")
    return canon.e164


def create_merchant_account(
    db: Session,
    *,
    consent_accepted: bool,
    phone_raw: str | None = None,
    email: str | None = None,
    hashed_password: str | None = None,
    display_name: str | None = None,
    business_name: str | None = None,
    sector: str | None = None,
    city: str | None = None,
    consent_version: str = CONSENT_VERSION,
    verified: bool = False,
    audit_action: str = "merchant.signup",
    request=None,
    metadata: dict[str, Any] | None = None,
) -> CreatedMerchant:
    """Crée un compte marchand, ou refuse sans rien écrire en cas de conflit.

    Le contrôle d'unicité précède toute écriture : un numéro déjà présent est
    refusé, jamais fusionné ni rattaché à un compte existant.
    """
    if not consent_accepted:
        raise SignupError(CONSENT_REQUIRED_MESSAGE, code="consent_required")

    normalized_email = (email or "").strip().lower() or None
    if normalized_email:
        existing_email = db.execute(
            select(User.id).where(User.email == normalized_email)
        ).scalars().first()
        if existing_email is not None:
            raise AccountAlreadyExists(code="email_already_registered")

    phone_e164 = canonical_phone_or_raise(phone_raw)
    if phone_e164:
        phone_owner = db.execute(
            select(User.id).where(User.phone_e164 == phone_e164)
        ).scalars().first()
        if phone_owner is not None:
            raise AccountAlreadyExists(code="phone_already_registered")

    clean_business_name = validate_business_name(business_name) if business_name else None
    clean_sector = validate_sector(sector)
    clean_city = validate_city(city)
    clean_display_name = validate_display_name(display_name)

    user = User(
        email=normalized_email,
        phone_number=(phone_raw or "").strip() or None,
        phone_e164=phone_e164,
        hashed_password=hashed_password,
        display_name=clean_display_name,
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=verified,
        # Le consentement est horodaté au moment exact de la création.
        consent_accepted_at=datetime.now(timezone.utc),
        consent_version=consent_version,
    )
    if verified:
        user.verified_at = user.consent_accepted_at
    db.add(user)
    db.flush()

    if clean_business_name is None:
        clean_business_name = (
            f"Commerce de {clean_display_name}" if clean_display_name else "Mon commerce"
        )
    # Valeurs par défaut réellement administrées : un changement Super Admin
    # s'applique aux nouveaux commerces, sans réécrire les commerces existants.
    runtime = {}
    try:
        from app.services.platform_settings_service import read_settings

        runtime = read_settings(db)
    except Exception:  # pragma: no cover - repli sur l'environnement
        runtime = {}
    business = Business(
        owner_user_id=user.id,
        name=clean_business_name,
        city=clean_city,
        sector=clean_sector,
        currency=str(runtime.get("default.currency") or "XOF")[:8],
        timezone=str(runtime.get("default.timezone") or "Africa/Lome")[:64],
    )
    db.add(business)
    db.flush()

    audit_metadata: dict[str, Any] = {
        "has_email": normalized_email is not None,
        "has_phone": phone_e164 is not None,
        "consent_version": consent_version,
    }
    if metadata:
        audit_metadata.update(metadata)
    record_audit(
        db,
        action=audit_action,
        resource_type="user",
        resource_id=user.id,
        business_id=business.id,
        actor=user,
        request=request,
        metadata=audit_metadata,
    )
    db.flush()
    return CreatedMerchant(user=user, business=business)
