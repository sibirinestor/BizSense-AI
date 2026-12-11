"""Service central de vérification OTP, indépendant des fournisseurs.

Un seul mécanisme pour l'e-mail (Resend) et WhatsApp (Meta Cloud API) :

- code numérique à 6 chiffres généré avec ``secrets`` (CSPRNG) ;
- expiration 5 minutes ;
- usage unique, invalidation après succès ;
- maximum 5 tentatives par code ;
- délai minimal 60 secondes avant renvoi ;
- limites de fréquence par utilisateur, destination, IP, période ;
- anciens codes invalidés de manière cohérente ;
- protection concurrence/rejeu par ``SELECT ... FOR UPDATE`` + ``UPDATE ... WHERE`` ;
- codes stockés uniquement sous forme HMAC-SHA256 avec contexte + identifiant ;
- comparaison à temps constant (``hmac.compare_digest``) ;
- erreurs génériques, aucune énumération de compte ;
- aucun canal mixé ; aucun code en clair en base, logs ou réponses API ;
- rate limiting partagé entre instances via ``SharedRateLimiter`` (DB) ;
- séparation vérification e-mail / vérification téléphone ;
- un canal n'est marqué vérifié qu'après validation correcte du code.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import PRODUCTION_ENVS, STAGING_ENVS, get_settings
from app.core.phone import canonicalize_phone_number, is_valid_e164
from app.core.rate_limit import RateLimitUnavailable, SharedRateLimiter, consume_many
from app.models.merchant import User
from app.models.verification_request import (
    CHANNEL_EMAIL,
    CHANNEL_WHATSAPP,
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_RESEND_DELAY_SECONDS,
    DEFAULT_TTL_SECONDS,
    PURPOSE_CHANGE_EMAIL,
    PURPOSE_CHANGE_PHONE,
    PURPOSE_LOGIN,  # réexporté pour auth.py
    PURPOSE_VERIFY_CHANNEL,
    STATUS_CANCELLED,
    STATUS_EXPIRED,
    STATUS_LOCKED,
    STATUS_PENDING,
    STATUS_VERIFIED,
    VERIFICATION_CHANNELS,
    VERIFICATION_PURPOSES,
    VerificationRequest,
)

_CODE_RE = re.compile(r"^[0-9]{6}$")
OTP_CONTEXT = "bizsense.otp.v1"
DESTINATION_CONTEXT = "bizsense.destination.v1"
IP_CONTEXT = "bizsense.ip.v1"

GENERIC_INVALID_MESSAGE = "Code de vérification invalide ou expiré."
GENERIC_REQUEST_MESSAGE = (
    "Si la demande est valide, un code de vérification a été envoyé. "
    "Vérifiez votre boîte de réception."
)
OTP_REQUEST_ACCEPTED = GENERIC_REQUEST_MESSAGE
MAX_ATTEMPTS = DEFAULT_MAX_ATTEMPTS
TTL_SECONDS = DEFAULT_TTL_SECONDS
RESEND_DELAY_SECONDS = DEFAULT_RESEND_DELAY_SECONDS

# Rate limiting partagé entre instances (base de données), aucun état mémoire-only.
OTP_TTL_SECONDS_DEFAULT = DEFAULT_TTL_SECONDS
OTP_MAX_ATTEMPTS_DEFAULT = DEFAULT_MAX_ATTEMPTS
OTP_RESEND_DELAY_SECONDS_DEFAULT = DEFAULT_RESEND_DELAY_SECONDS
OTP_REQUESTS_PER_HOUR_PER_USER_DEFAULT = 5
OTP_REQUESTS_PER_HOUR_PER_DESTINATION_DEFAULT = 5
OTP_REQUESTS_PER_HOUR_PER_IP_DEFAULT = 20
OTP_CONFIRM_ATTEMPTS_PER_HOUR_PER_IP_DEFAULT = 50
OTP_CONFIRM_ATTEMPTS_PER_HOUR_PER_DESTINATION_DEFAULT = 50
MIN_OTP_SECRET_LENGTH = 32

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class OtpError(ValueError):
    """Erreur OTP générique ; ne révèle jamais l'existence d'un compte."""

    def __init__(self, message: str = GENERIC_INVALID_MESSAGE, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class OtpRateLimitError(OtpError):
    def __init__(
        self,
        message: str = "Trop de demandes. Réessayez plus tard.",
        *,
        retry_after: int = 60,
    ) -> None:
        super().__init__(message, status_code=429)
        self.retry_after = max(1, int(retry_after))


class OtpProviderUnavailable(OtpError):
    def __init__(self, message: str = "Verification message could not be sent.") -> None:
        super().__init__(message, status_code=503)


@dataclass(frozen=True)
class IssuedOtp:
    verification_id: str
    code: str  # transmis uniquement au fournisseur, jamais persisté en clair ni renvoyé par l'API
    channel: str
    purpose: str
    expires_at: datetime
    resend_available_at: datetime
    expires_in: int
    resend_after: int


@dataclass(frozen=True)
class VerifiedOtp:
    verification_id: str
    channel: str
    purpose: str
    verified_at: datetime


def _secret(settings=None) -> bytes:
    cfg = settings or get_settings()
    env = (getattr(cfg, "app_env", "") or "").strip().lower()
    dedicated = (getattr(cfg, "otp_hash_secret", "") or "").strip()
    legacy = (getattr(cfg, "auth_secret_key", "") or "").strip()
    # OTP_HASH_SECRET préféré. En production/staging il est obligatoire, fort et
    # distinct de AUTH_SECRET_KEY. En local/test uniquement, AUTH_SECRET_KEY peut
    # servir de repli ; aucune valeur par défaut connue n'est jamais utilisée.
    if dedicated:
        key_value = dedicated
    elif env in PRODUCTION_ENVS or env in STAGING_ENVS:
        key_value = ""
    else:
        key_value = legacy
    if not key_value:
        raise OtpError("OTP hash secret is not configured.", status_code=503)
    if env in PRODUCTION_ENVS or env in STAGING_ENVS:
        if len(key_value) < MIN_OTP_SECRET_LENGTH or key_value == legacy:
            raise OtpError("OTP hash secret is not strong enough.", status_code=503)
    return key_value.encode("utf-8")


def generate_otp_code() -> str:
    """Code numérique à 6 chiffres, CSPRNG ; zéro-padded."""
    return f"{secrets.randbelow(10**6):06d}"


def normalize_code(value: str | None) -> str:
    """Retourne le code seulement s'il est strictement composé de six chiffres.

    Aucun nettoyage silencieux : ``12-34-56`` n'est pas transformé en code valide.
    """
    if isinstance(value, str) and _CODE_RE.match(value):
        return value
    return ""


def normalize_destination(channel: str, destination: str | None) -> str | None:
    """Normalise la destination strictement selon le canal."""
    if destination is None:
        return None
    raw = destination.strip()
    if not raw:
        return None
    if channel == CHANNEL_EMAIL:
        email = raw.strip().lower()
        # Validation stricte e-mail.
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            return None
        if len(email) > 255:
            return None
        return email
    if channel == CHANNEL_WHATSAPP:
        canon = canonicalize_phone_number(raw, default_region="TG")
        if canon.is_ambiguous or not canon.e164 or not is_valid_e164(canon.e164):
            return None
        # Ne jamais supposer un numéro valide uniquement parce qu'il commence par +228.
        return canon.e164
    return None


def _hash_secret(secret: bytes, context: str, value: str) -> str:
    return hmac.new(secret, f"{context}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def hash_destination(channel: str, destination: str, *, secret: bytes | None = None) -> str:
    key = secret or _secret()
    return _hash_secret(key, f"{DESTINATION_CONTEXT}:{channel}", destination)


def hash_ip(ip: str | None, *, secret: bytes | None = None) -> str | None:
    if not ip:
        return None
    key = secret or _secret()
    return _hash_secret(key, IP_CONTEXT, ip.strip())


def hash_otp(
    code: str,
    *,
    verification_id: str,
    channel: str,
    purpose: str,
    destination_hash: str,
    secret: bytes | None = None,
) -> str:
    """Empreinte HMAC-SHA256 du code, liée contexte + identifiant de vérification."""
    key = secret or _secret()
    normalized = normalize_code(code)
    if not normalized:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    context = f"{OTP_CONTEXT}:{channel}:{purpose}:{destination_hash}"
    return hmac.new(
        key,
        f"{context}:{verification_id}:{normalized}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def mask_destination(channel: str, destination: str | None) -> str | None:
    if not destination:
        return None
    if channel == CHANNEL_EMAIL:
        local, _, domain = destination.partition("@")
        if not local:
            return f"***@{domain}" if domain else None
        first = local[0]
        return f"{first}***@{domain}" if domain else None
    # Téléphone : conserver indicatif + 2 derniers chiffres.
    digits = "".join(ch for ch in destination if ch.isdigit())
    if len(digits) < 4:
        return None
    if destination.startswith("+"):
        country = digits[:3]
        return f"+{country}***{digits[-2:]}"
    return f"***{digits[-2:]}"


def _settings_limits():
    settings = get_settings()
    ttl = int(getattr(settings, "otp_ttl_seconds", TTL_SECONDS) or TTL_SECONDS)
    max_attempts = int(getattr(settings, "otp_max_attempts", MAX_ATTEMPTS) or MAX_ATTEMPTS)
    resend = int(
        getattr(settings, "otp_resend_delay_seconds", RESEND_DELAY_SECONDS) or RESEND_DELAY_SECONDS
    )
    # Limites strictement non affaiblissables ; aucune variable PHONE_VERIFICATION_* historique
    # ne peut étendre TTL, augmenter tentatives ou réduire renvoi.
    pv_ttl_minutes = getattr(settings, "phone_verification_code_ttl_minutes", None)
    if pv_ttl_minutes is not None:
        try:
            ttl = min(ttl, int(pv_ttl_minutes) * 60)
        except (TypeError, ValueError):
            pass
    pv_max = getattr(settings, "phone_verification_max_attempts", None)
    if pv_max is not None:
        try:
            max_attempts = min(max_attempts, int(pv_max))
        except (TypeError, ValueError):
            pass
    pv_resend = getattr(settings, "phone_verification_resend_cooldown_seconds", None)
    if pv_resend is not None:
        try:
            resend = max(resend, int(pv_resend))
        except (TypeError, ValueError):
            pass
    ttl = min(300, max(60, int(ttl)))
    max_attempts = min(5, max(1, int(max_attempts)))
    resend = max(60, int(resend))
    return ttl, max_attempts, resend


def _request_limits():
    settings = get_settings()
    return (
        int(getattr(settings, "otp_requests_per_hour_per_user", OTP_REQUESTS_PER_HOUR_PER_USER_DEFAULT)),
        int(
            getattr(
                settings, "otp_requests_per_hour_per_destination", OTP_REQUESTS_PER_HOUR_PER_DESTINATION_DEFAULT
            )
        ),
        int(getattr(settings, "otp_requests_per_hour_per_ip", OTP_REQUESTS_PER_HOUR_PER_IP_DEFAULT)),
    )


def _count_since(db: Session, *, column, value, since: datetime) -> int:
    if value is None:
        return 0
    return int(
        db.execute(
            select(func.count(VerificationRequest.id)).where(
                column == value, VerificationRequest.created_at >= since
            )
        ).scalar_one()
        or 0
    )


def _check_request_rate_limits(
    db: Session,
    *,
    user_id: str,
    destination_hash: str,
    ip_hash: str | None,
    now: datetime,
    purpose: str = PURPOSE_VERIFY_CHANNEL,
    channel: str = "",
) -> None:
    """Rate limiting atomique persistant PostgreSQL; aucun fallback mémoire; 503 DB."""
    per_user, per_dest, per_ip = _request_limits()
    scope = f"{channel}:{purpose}"
    entries = [
        (
            SharedRateLimiter(max_attempts=per_user, window_seconds=3600, prefix="otp-request-user"),
            f"{scope}:user:{user_id}",
        ),
        (
            SharedRateLimiter(max_attempts=per_dest, window_seconds=3600, prefix="otp-request-dest"),
            f"{scope}:dest:{destination_hash}",
        ),
    ]
    if ip_hash:
        entries.append(
            (
                SharedRateLimiter(max_attempts=per_ip, window_seconds=3600, prefix="otp-request-ip"),
                f"{scope}:ip:{ip_hash}",
            )
        )
    try:
        blocked = consume_many(entries, now=now, db=db)
    except RateLimitUnavailable as exc:
        raise OtpProviderUnavailable("Rate limiting store unavailable.") from exc
    if blocked:
        raise OtpRateLimitError(retry_after=3600)


def _check_confirm_rate_limits(
    db: Session,
    *,
    destination_hash: str,
    ip_hash: str | None,
    user_id: str,
    purpose: str,
    channel: str,
) -> None:
    """Plafond confirmation par utilisateur, destination, IP, purpose, canal; atomique."""
    settings = get_settings()
    per_dest = int(
        getattr(
            settings,
            "otp_confirm_attempts_per_hour_per_destination",
            OTP_CONFIRM_ATTEMPTS_PER_HOUR_PER_DESTINATION_DEFAULT,
        )
    )
    per_ip = int(
        getattr(settings, "otp_confirm_attempts_per_hour_per_ip", OTP_CONFIRM_ATTEMPTS_PER_HOUR_PER_IP_DEFAULT)
    )
    scope = f"{channel}:{purpose}"
    now = utcnow()
    # Ordre identique aux demandes : utilisateur, destination, IP. Cela évite
    # les interblocages entre une demande et une confirmation concurrentes.
    entries = [
        (
            SharedRateLimiter(max_attempts=per_dest, window_seconds=3600, prefix="otp-confirm-user"),
            f"{scope}:user:{user_id}",
        ),
        (
            SharedRateLimiter(max_attempts=per_dest, window_seconds=3600, prefix="otp-confirm-dest"),
            f"{scope}:dest:{destination_hash}",
        ),
    ]
    if ip_hash:
        entries.append(
            (
                SharedRateLimiter(max_attempts=per_ip, window_seconds=3600, prefix="otp-confirm-ip"),
                f"{scope}:ip:{ip_hash}",
            )
        )
    try:
        blocked = consume_many(entries, now=now, db=db)
    except RateLimitUnavailable as exc:
        raise OtpProviderUnavailable("Rate limiting store unavailable.") from exc
    if blocked:
        raise OtpRateLimitError(retry_after=3600)


def _purpose_channel_allowed(purpose: str, channel: str) -> bool:
    """Interdit les combinaisons qui n'ont aucun sens métier.

    ``change_email`` ne peut jamais être validé par WhatsApp et
    ``change_phone`` ne peut jamais l'être par e-mail.
    """
    if purpose not in VERIFICATION_PURPOSES or channel not in VERIFICATION_CHANNELS:
        return False
    if purpose == PURPOSE_CHANGE_EMAIL:
        return channel == CHANNEL_EMAIL
    if purpose == PURPOSE_CHANGE_PHONE:
        return channel == CHANNEL_WHATSAPP
    return True


def _destination_for_user(
    user: User, channel: str, purpose: str = PURPOSE_VERIFY_CHANNEL
) -> str | None:
    """Destination exacte liée au purpose ; change_* cible pending_*, jamais canal courant."""
    if not _purpose_channel_allowed(purpose, channel):
        return None
    if channel == CHANNEL_EMAIL:
        if purpose == PURPOSE_CHANGE_EMAIL:
            return normalize_destination(channel, getattr(user, "pending_email", None))
        return normalize_destination(channel, user.email)
    if channel == CHANNEL_WHATSAPP:
        if purpose == PURPOSE_CHANGE_PHONE:
            return normalize_destination(channel, getattr(user, "pending_phone", None))
        return normalize_destination(channel, user.phone_e164)
    return None


def _resolve_destination(
    user: User,
    channel: str,
    purpose: str,
    destination: str | None,
) -> str:
    """Résout et lie strictement la destination au purpose demandé.

    Une destination fournie par le client ne peut jamais détourner un OTP de
    vérification de compte vers une adresse arbitraire, ni remplacer la
    destination en attente d'un changement de canal.
    """
    own = _destination_for_user(user, channel, purpose)
    if not own:
        raise OtpError("Destination de vérification invalide ou absente.", status_code=400)
    if destination is None:
        return own
    normalized = normalize_destination(channel, destination)
    if not normalized or not hmac.compare_digest(normalized, own):
        raise OtpError("Destination de vérification invalide ou absente.", status_code=400)
    return own


def request_otp(
    db: Session,
    *,
    user: User,
    channel: str,
    purpose: str = PURPOSE_VERIFY_CHANNEL,
    destination: str | None = None,
    ip: str | None = None,
    now: datetime | None = None,
) -> IssuedOtp:
    """Crée une demande OTP. Ne commite pas. Ne renvoie jamais de code en API."""
    if channel not in VERIFICATION_CHANNELS:
        raise OtpError("Canal de vérification invalide.", status_code=400)
    if not _purpose_channel_allowed(purpose, channel):
        raise OtpError("Purpose de vérification invalide.", status_code=400)

    settings = get_settings()
    key = _secret(settings)
    now_dt = now or utcnow()
    ttl_seconds, max_attempts, resend_delay = _settings_limits()

    # La destination est toujours celle du compte (ou celle en attente pour un
    # changement) : un client ne peut pas faire envoyer un code ailleurs.
    normalized = _resolve_destination(user, channel, purpose, destination)

    destination_hash = hash_destination(channel, normalized, secret=key)
    ip_hash = hash_ip(ip, secret=key)

    # Délai minimal entre deux envois pour le même contexte, y compris via la
    # route de demande initiale (pas seulement /resend). Un code récent ne doit
    # jamais être remplacé en boucle.
    last = db.execute(
        select(VerificationRequest)
        .where(
            VerificationRequest.user_id == user.id,
            VerificationRequest.channel == channel,
            VerificationRequest.purpose == purpose,
            VerificationRequest.destination_hash == destination_hash,
        )
        .order_by(VerificationRequest.created_at.desc())
        .with_for_update()
    ).scalars().first()
    if last is not None:
        resend_at = as_utc(last.resend_available_at)
        if resend_at is not None and now_dt < resend_at:
            remaining = max(1, int((resend_at - now_dt).total_seconds()))
            raise OtpRateLimitError(
                "Un code a déjà été envoyé récemment. Patientez avant de redemander.",
                retry_after=remaining,
            )

    _check_request_rate_limits(db, user_id=user.id, destination_hash=destination_hash, ip_hash=ip_hash, now=now_dt, purpose=purpose, channel=channel)

    # Invalidation cohérente : annuler les codes pending précédents (même canal/objet/destination).
    olds = db.execute(
        select(VerificationRequest)
        .where(
            VerificationRequest.user_id == user.id,
            VerificationRequest.channel == channel,
            VerificationRequest.purpose == purpose,
            VerificationRequest.destination_hash == destination_hash,
            VerificationRequest.status == STATUS_PENDING,
        )
        .with_for_update()
    ).scalars().all()
    for old in olds:
        old.status = STATUS_CANCELLED
        old.cancelled_at = now_dt
        old.updated_at = now_dt
    if olds:
        # Écrire l'annulation avant l'insertion : l'index unique partiel ne doit
        # jamais voir deux codes pending pour le même contexte.
        db.flush()

    code = generate_otp_code()
    verification_id = secrets.token_hex(16)  # uuid-like ; sera remplacé par l'id DB si besoin
    # On utilise un identifiant stable pour le hash ; la PK sera la même valeur.
    otp_hash_value = hash_otp(
        code,
        verification_id=verification_id,
        channel=channel,
        purpose=purpose,
        destination_hash=destination_hash,
        secret=key,
    )
    expires_at = now_dt + timedelta(seconds=ttl_seconds)
    resend_available_at = now_dt + timedelta(seconds=resend_delay)
    row = VerificationRequest(
        id=verification_id,
        user_id=user.id,
        channel=channel,
        purpose=purpose,
        destination_hash=destination_hash,
        destination_masked=mask_destination(channel, normalized),
        ip_hash=ip_hash,
        otp_hash=otp_hash_value,
        status=STATUS_PENDING,
        attempts=0,
        max_attempts=max_attempts,
        expires_at=expires_at,
        last_sent_at=now_dt,
        resend_available_at=resend_available_at,
        created_at=now_dt,
        updated_at=now_dt,
    )
    try:
        # Savepoint : une course concurrente sur l'index unique partiel ne doit
        # pas invalider le reste de la transaction métier.
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError as exc:
        raise OtpRateLimitError(
            "Une demande de code est déjà en cours. Patientez avant de réessayer.",
            retry_after=resend_delay,
        ) from exc

    return IssuedOtp(
        verification_id=verification_id,
        code=code,
        channel=channel,
        purpose=purpose,
        expires_at=expires_at,
        resend_available_at=resend_available_at,
        expires_in=ttl_seconds,
        resend_after=resend_delay,
    )


def resend_otp(
    db: Session,
    *,
    user: User,
    channel: str,
    purpose: str = PURPOSE_VERIFY_CHANNEL,
    destination: str | None = None,
    ip: str | None = None,
    now: datetime | None = None,
    verification_id: str | None = None,
) -> IssuedOtp:
    """Renvoi : respecte le délai minimal 60 s et invalide l'ancien code."""
    if channel not in VERIFICATION_CHANNELS:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    if not _purpose_channel_allowed(purpose, channel):
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    settings = get_settings()
    now_dt = now or utcnow()
    _, _, resend_delay = _settings_limits()
    key = _secret(settings)
    normalized = _resolve_destination(user, channel, purpose, destination)
    destination_hash = hash_destination(channel, normalized, secret=key)

    conditions = [
        VerificationRequest.user_id == user.id,
        VerificationRequest.channel == channel,
        VerificationRequest.purpose == purpose,
        VerificationRequest.destination_hash == destination_hash,
    ]
    if verification_id:
        conditions.append(VerificationRequest.id == verification_id)
    last = db.execute(
        select(VerificationRequest)
        .where(*conditions)
        .order_by(VerificationRequest.created_at.desc())
        .with_for_update()
    ).scalars().first()
    if verification_id and last is None:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    if last is not None:
        resend_at = as_utc(last.resend_available_at)
        if resend_at is not None and now_dt < resend_at:
            remaining = max(1, int((resend_at - now_dt).total_seconds()))
            raise OtpRateLimitError(
                "Un code a déjà été envoyé récemment. Patientez avant de redemander.",
                retry_after=remaining,
            )

    return request_otp(
        db,
        user=user,
        channel=channel,
        purpose=purpose,
        destination=normalized,
        ip=ip,
        now=now_dt,
    )


def confirm_otp(
    db: Session,
    *,
    user: User,
    channel: str,
    code: str,
    purpose: str = PURPOSE_VERIFY_CHANNEL,
    verification_id: str | None = None,
    ip: str | None = None,
    now: datetime | None = None,
) -> VerifiedOtp:
    """Vérifie et consomme le code. Tous les échecs sont génériques."""
    if channel not in VERIFICATION_CHANNELS:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    if not _purpose_channel_allowed(purpose, channel):
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)

    if not isinstance(code, str) or not _CODE_RE.match(code):
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    normalized = code
    if not _CODE_RE.match(normalized):
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)

    settings = get_settings()
    key = _secret(settings)
    now_dt = now or utcnow()
    ip_hash = hash_ip(ip, secret=key)

    # Destination actuelle du compte ; un code lié à une ancienne destination ne valide pas la nouvelle.
    normalized_destination = _destination_for_user(user, channel, purpose)
    if not normalized_destination:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    destination_hash = hash_destination(channel, normalized_destination, secret=key)

    _check_confirm_rate_limits(db, destination_hash=destination_hash, ip_hash=ip_hash, user_id=user.id, purpose=purpose, channel=channel)

    if verification_id:
        row = db.execute(
            select(VerificationRequest)
            .where(
                VerificationRequest.id == verification_id,
                VerificationRequest.user_id == user.id,
                VerificationRequest.channel == channel,
                VerificationRequest.purpose == purpose,
                VerificationRequest.destination_hash == destination_hash,
                VerificationRequest.status == STATUS_PENDING,
            )
            .with_for_update()
        ).scalar_one_or_none()
    else:
        row = db.execute(
            select(VerificationRequest)
            .where(
                VerificationRequest.user_id == user.id,
                VerificationRequest.channel == channel,
                VerificationRequest.purpose == purpose,
                VerificationRequest.destination_hash == destination_hash,
                VerificationRequest.status == STATUS_PENDING,
            )
            .order_by(VerificationRequest.created_at.desc())
            .with_for_update()
        ).scalars().first()

    if row is None:
        # Un code verrouillé après le plafond de tentatives reste un refus de
        # débit (429), pas une simple erreur de code. Aucun détail n'est révélé.
        locked = db.execute(
            select(VerificationRequest)
            .where(
                VerificationRequest.user_id == user.id,
                VerificationRequest.channel == channel,
                VerificationRequest.purpose == purpose,
                VerificationRequest.destination_hash == destination_hash,
                VerificationRequest.status == STATUS_LOCKED,
            )
            .order_by(VerificationRequest.created_at.desc())
            .with_for_update()
        ).scalars().first()
        if locked is not None:
            locked_expires = as_utc(locked.expires_at)
            retry_after = 60
            if locked_expires is not None and locked_expires > now_dt:
                retry_after = max(1, int((locked_expires - now_dt).total_seconds()))
            raise OtpRateLimitError(
                "Trop de tentatives. Demandez un nouveau code.",
                retry_after=retry_after,
            )
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)

    expires_at = as_utc(row.expires_at)
    if expires_at is None or expires_at <= now_dt:
        db.execute(
            update(VerificationRequest)
            .where(VerificationRequest.id == row.id, VerificationRequest.status == STATUS_PENDING)
            .values(status=STATUS_EXPIRED, updated_at=now_dt)
            .execution_options(synchronize_session=False)
        )
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)

    if int(row.attempts) >= int(row.max_attempts):
        db.execute(
            update(VerificationRequest)
            .where(VerificationRequest.id == row.id, VerificationRequest.status == STATUS_PENDING)
            .values(status=STATUS_LOCKED, updated_at=now_dt)
            .execution_options(synchronize_session=False)
        )
        raise OtpRateLimitError("Trop de tentatives. Demandez un nouveau code.")

    # Incrément atomique : impossible de dépasser le plafond même concurrent.
    attempt = db.execute(
        update(VerificationRequest)
        .where(
            VerificationRequest.id == row.id,
            VerificationRequest.status == STATUS_PENDING,
            VerificationRequest.attempts < VerificationRequest.max_attempts,
        )
        .values(attempts=VerificationRequest.attempts + 1, updated_at=now_dt)
        .execution_options(synchronize_session=False)
    )
    if attempt.rowcount != 1:
        db.execute(
            update(VerificationRequest)
            .where(VerificationRequest.id == row.id, VerificationRequest.status == STATUS_PENDING)
            .values(status=STATUS_LOCKED, updated_at=now_dt)
            .execution_options(synchronize_session=False)
        )
        raise OtpRateLimitError("Trop de tentatives. Demandez un nouveau code.")

    db.flush()
    db.refresh(row)

    expected = hash_otp(
        normalized,
        verification_id=row.id,
        channel=row.channel,
        purpose=row.purpose,
        destination_hash=row.destination_hash,
        secret=key,
    )
    if not hmac.compare_digest(row.otp_hash, expected):
        if int(row.attempts) >= int(row.max_attempts):
            db.execute(
                update(VerificationRequest)
                .where(VerificationRequest.id == row.id, VerificationRequest.status == STATUS_PENDING)
                .values(status=STATUS_LOCKED, updated_at=now_dt)
                .execution_options(synchronize_session=False)
            )
            db.refresh(row)
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)

    # Succès atomique + invalidation après succès + rejeu impossible.
    consumed = db.execute(
        update(VerificationRequest)
        .where(VerificationRequest.id == row.id, VerificationRequest.status == STATUS_PENDING)
        .values(status=STATUS_VERIFIED, verified_at=now_dt, updated_at=now_dt)
        .execution_options(synchronize_session=False)
    )
    if consumed.rowcount != 1:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)

    return VerifiedOtp(
        verification_id=row.id, channel=row.channel, purpose=row.purpose, verified_at=now_dt
    )


def mark_channel_verified(
    db: Session,
    *,
    user: User,
    channel: str,
    purpose: str = PURPOSE_VERIFY_CHANNEL,
    now: datetime | None = None,
) -> None:
    """Marque le canal vérifié UNIQUEMENT après validation correcte du code ET purpose verify_channel."""
    if purpose != PURPOSE_VERIFY_CHANNEL or channel not in VERIFICATION_CHANNELS:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    now_dt = now or utcnow()
    # Ceinture et bretelles : une preuve « verify_channel » consommée doit
    # exister pour CET utilisateur, CE canal ET la destination actuelle. Un
    # appel direct, ou une preuve obtenue avant un changement de destination,
    # ne suffit jamais.
    current_destination = _destination_for_user(user, channel, PURPOSE_VERIFY_CHANNEL)
    if not current_destination:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    destination_hash = hash_destination(channel, current_destination)
    proof = db.execute(
        select(VerificationRequest.id).where(
            VerificationRequest.user_id == user.id,
            VerificationRequest.channel == channel,
            VerificationRequest.purpose == PURPOSE_VERIFY_CHANNEL,
            VerificationRequest.destination_hash == destination_hash,
            VerificationRequest.status == STATUS_VERIFIED,
        )
    ).first()
    if proof is None:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    if channel == CHANNEL_EMAIL:
        user.is_verified = True
        user.verified_at = now_dt
        user.verification_nonce = None
    elif channel == CHANNEL_WHATSAPP:
        if user.phone_e164:
            user.phone_verified_at = now_dt
            user.phone_verification_method = "whatsapp_otp"
            user.phone_verified_e164 = user.phone_e164
    db.flush()



def apply_email_change(db: Session, *, user: User, now: datetime | None = None) -> None:
    """Applique change_email atomiquement après OTP; ancien email reste jusqu'ici."""
    now_dt = now or utcnow()
    locked_user = db.execute(
        select(User).where(User.id == user.id).with_for_update()
    ).scalar_one()
    pending = normalize_destination(CHANNEL_EMAIL, getattr(locked_user, "pending_email", None))
    if not pending:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    # Re-vérifier l'unicité dans la transaction ; la contrainte DB reste la
    # barrière finale contre deux changements concurrents.
    existing = db.execute(
        select(User.id).where(User.email == pending, User.id != locked_user.id)
    ).scalar_one_or_none()
    if existing is not None:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    try:
        with db.begin_nested():
            locked_user.email = pending
            locked_user.is_verified = True
            locked_user.verified_at = now_dt
            locked_user.verification_nonce = None
            locked_user.pending_email = None
            db.flush()
    except IntegrityError as exc:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400) from exc


def apply_phone_change(db: Session, *, user: User, now: datetime | None = None) -> None:
    """Applique change_phone atomiquement après OTP; ancien numéro reste jusqu'ici."""
    now_dt = now or utcnow()
    locked_user = db.execute(
        select(User).where(User.id == user.id).with_for_update()
    ).scalar_one()
    pending = normalize_destination(CHANNEL_WHATSAPP, getattr(locked_user, "pending_phone", None))
    if not pending:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    existing = db.execute(
        select(User.id).where(
            (User.phone_e164 == pending) | (User.phone_number == pending),
            User.id != locked_user.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400)
    try:
        with db.begin_nested():
            locked_user.phone_number = pending
            locked_user.phone_e164 = pending
            locked_user.phone_verified_at = now_dt
            locked_user.phone_verification_method = "whatsapp_otp"
            locked_user.phone_verified_e164 = pending
            locked_user.pending_phone = None
            db.flush()
    except IntegrityError as exc:
        raise OtpError(GENERIC_INVALID_MESSAGE, status_code=400) from exc


def cancel_otp(
    db: Session,
    *,
    verification_id: str,
    user_id: str | None,
    now: datetime | None = None,
) -> bool:
    now_dt = now or utcnow()
    stmt = (
        update(VerificationRequest)
        .where(VerificationRequest.id == verification_id, VerificationRequest.status == STATUS_PENDING)
        .values(status=STATUS_CANCELLED, cancelled_at=now_dt, updated_at=now_dt)
        .execution_options(synchronize_session=False)
    )
    if user_id is not None:
        stmt = stmt.where(VerificationRequest.user_id == user_id)
    result = db.execute(stmt)
    return result.rowcount == 1


def count_recent_requests(
    db: Session, *, column, value, since: datetime
) -> int:
    return int(
        db.execute(
            select(func.count(VerificationRequest.id)).where(
                column == value, VerificationRequest.created_at >= since
            )
        ).scalar_one()
        or 0
    )
