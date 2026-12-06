import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.assistant_language import (
    locale_status,
    normalize_preferred_locale,
    normalize_locale,
)
from app.api.deps import (
    get_current_active_user,
    get_db,
    get_phone_verification_provider,
)
from app.core.client_ip import resolve_client_ip
from app.core.config import (
    get_settings,
    load_settings,
    phone_code_exposure_allowed,
)
from app.core.consent import CONSENT_VERSION
from app.core.phone import canonicalize_phone_number
from app.core.rate_limit import RateLimitUnavailable, SharedRateLimiter, consume_many
from app.core.security import (
    JWT_ALGORITHM,
    create_access_token,
    hash_password,
    password_fingerprint,
    verify_password,
)
from app.core.session_cookies import (
    clear_session_cookies,
    cookie_mode,
    set_session_cookies,
)
from app.messaging.base import MessagingProvider
from app.messaging.simulated import SimulatedWhatsAppProvider
from app.models.enums import UserRole
from app.models.merchant import User
from app.schemas.auth import (
    AuthMeResponse,
    EmailChangeConfirmRequest,
    EmailChangeRequest,
    ForgotPasswordRequest,
    GoogleLoginRequest,
    LoginRequest,
    OtpRequest,
    OtpVerifyRequest,
    PhoneChangeConfirmRequest,
    PhoneVerificationConfirmRequest,
    PreferencesUpdate,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserRead,
)
from app.services import otp_service
from app.services.audit_service import record_audit
from app.services.authorization_service import get_user_business_ids
from app.services.email_service import (
    EmailDeliveryError,
    send_password_reset_email,
    send_verification_email,
)
from app.services.google_oauth_service import (
    GoogleOAuthError,
    exchange_code_for_identity,
    google_oauth_configured,
)
from app.services.merchant_signup_service import (
    SignupError,
    create_merchant_account,
)
from app.services.otp_service import (
    CHANNEL_EMAIL,
    CHANNEL_WHATSAPP,
    PURPOSE_CHANGE_EMAIL,
    PURPOSE_CHANGE_PHONE,
    PURPOSE_LOGIN,
    PURPOSE_VERIFY_CHANNEL,
    OtpError,
    OtpProviderUnavailable,
    OtpRateLimitError,
)
from app.services.verification_delivery import deliver_otp, deliver_whatsapp_otp

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

_settings = get_settings()
login_rate_limiter = SharedRateLimiter(
    max_attempts=_settings.auth_login_max_attempts,
    window_seconds=_settings.auth_login_window_seconds,
    prefix="auth-login",
)
RESEND_VERIFICATION_COOLDOWN_SECONDS = 60
RESET_REQUEST_COOLDOWN_SECONDS = 60
reset_request_ip_limiter = SharedRateLimiter(max_attempts=10, window_seconds=3600, prefix="reset-request")
reset_request_cooldown_limiter = SharedRateLimiter(
    max_attempts=1,
    window_seconds=RESET_REQUEST_COOLDOWN_SECONDS,
    prefix="reset-cooldown",
)
resend_verification_cooldown_limiter = SharedRateLimiter(
    max_attempts=1,
    window_seconds=RESEND_VERIFICATION_COOLDOWN_SECONDS,
    prefix="resend-verification-cooldown",
)
resend_verification_ip_limiter = SharedRateLimiter(
    max_attempts=10, window_seconds=3600, prefix="resend-verification-ip"
)
registration_limiter = SharedRateLimiter(max_attempts=5, window_seconds=3600, prefix="register")
# La connexion Google est publique : plafond par IP pour éviter la création
# massive de comptes. Un succès remet le compteur à zéro.
google_login_limiter = SharedRateLimiter(
    max_attempts=10, window_seconds=3600, prefix="google-login"
)
# Une demande de code par numéro, plafonnée par IP : le débit par compte est
# déjà contrôlé en base (cooldown + plafond horaire).
otp_request_limiter = SharedRateLimiter(max_attempts=10, window_seconds=3600, prefix="otp-request")
otp_verify_limiter = SharedRateLimiter(max_attempts=10, window_seconds=3600, prefix="otp-verify")

# Empreinte bcrypt factice : égalise le temps de réponse quand l'e-mail est
# inconnu, pour ne pas révéler l'existence d'un compte par le timing.
_DUMMY_BCRYPT_HASH = "$2b$12$IC.W/sRGAsQn5aQiLSVqZuWFs4prX0r7UM/8dTpO6ex6DXZX9oqJ2"


def _consume_or_503(limiter: SharedRateLimiter, key: str, db: Session) -> bool:
    """Consomme atomiquement une limite ; base indisponible => 503 contrôlé."""
    try:
        return limiter.consume(key, db=db)
    except RateLimitUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable.",
        ) from exc


def _raise_otp_http(exc: OtpError) -> None:
    headers = None
    if isinstance(exc, OtpRateLimitError):
        headers = {"Retry-After": str(exc.retry_after)}
    raise HTTPException(status_code=exc.status_code, detail=exc.message, headers=headers) from exc


def _issue_verification_token(user: User) -> str:
    """JWT vérification e-mail, lié au mail courant et à un nonce à usage unique."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    nonce = uuid4().hex
    user.verification_nonce = nonce
    payload = {
        "sub": user.id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.verification_token_ttl_hours)).timestamp()),
        "type": "verify",
        "email": (user.email or "").strip().lower(),
        "nonce": nonce,
        "pwd": password_fingerprint(user.hashed_password),
    }
    return jwt.encode(payload, settings.auth_secret_key, algorithm=JWT_ALGORITHM)


def _issue_reset_token(user: User) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.password_reset_token_ttl_minutes)).timestamp()),
        "type": "reset",
        # Lie le jeton au mot de passe courant : il devient inutilisable après reset.
        "pwd": password_fingerprint(user.hashed_password),
    }
    return jwt.encode(payload, settings.auth_secret_key, algorithm=JWT_ALGORITHM)


def _decode_token(token: str, *, expected_type: str) -> dict:
    settings = get_settings()
    label = "verification" if expected_type == "verify" else "reset"
    try:
        decoded = jwt.decode(
            token,
            settings.auth_secret_key,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{label.capitalize()} token expired",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {label} token",
        ) from exc
    if decoded.get("type") != expected_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {label} token type",
        )
    return decoded


def _dev_mode() -> bool:
    return get_settings().app_env.lower() in {"dev", "development", "test", "local"}


def _try_send(*, sender, to: str, token: str) -> bool:
    try:
        sender(to=to, token=token)
        return True
    except EmailDeliveryError:
        logger.exception("Transactional email delivery failed")
        return False
    except Exception:
        logger.exception("Unexpected transactional email error")
        return False


# Message unique pour tous les conflits d'identité : ne révèle jamais si c'est
# l'e-mail ou le numéro qui est déjà utilisé (énumération de comptes).
REGISTRATION_ACCEPTED_MESSAGE = (
    "Si vos informations sont correctes, vérifiez votre e-mail ou votre numéro "
    "pour continuer. Aucun nouveau compte n’est créé avec des identifiants déjà utilisés."
)
OTP_REQUEST_ACCEPTED = (
    "Si ce numéro correspond à un compte BizSense, un code vient d'être envoyé "
    "sur WhatsApp."
)
GENERIC_OTP_INVALID = "Code de vérification invalide ou expiré."


def _canonical_phone_or_400(raw: str) -> str:
    canon = canonicalize_phone_number(raw)
    if canon.is_ambiguous or not canon.e164:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Numéro de téléphone ambigu ou non reconnu. Utilisez le format international (ex. +228 90 00 00 00).",
        )
    return canon.e164


def _phone_already_used(db: Session, phone_e164: str) -> bool:
    existing = db.execute(
        select(User.id).where(User.phone_e164 == phone_e164)
    ).scalar_one_or_none()
    return existing is not None


async def _deliver_whatsapp_code(issued, *, destination: str, provider: MessagingProvider, settings) -> None:
    """Livre un code WhatsApp : template Cloud approuvé ou simulateur local."""
    await deliver_whatsapp_otp(
        issued, destination=destination, provider=provider, settings=settings
    )


def _registration_accepted_without_account_change() -> dict:
    """Réponse non énumérative : ne pas indiquer si l'identité existe déjà."""
    return {
        "status": "ok",
        "message": REGISTRATION_ACCEPTED_MESSAGE,
        "verification_required": True,
        "phone_verification_required": False,
    }


@router.post("/register", response_model=dict)
def register(
    payload: RegisterRequest,
    request: Request,
    http_response: Response,
    db: Session = Depends(get_db),
):
    registration_key = f"register:{_client_ip(request)}"
    if _consume_or_503(registration_limiter, registration_key, db):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many registration attempts. Please retry later.")
    if not payload.accept_terms:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vous devez accepter les conditions d'utilisation et la politique de confidentialité.",
        )

    try:
        created = create_merchant_account(
            db,
            consent_accepted=payload.accept_terms,
            phone_raw=payload.phone_number,
            email=payload.email,
            hashed_password=hash_password(payload.password) if payload.password else None,
            display_name=payload.display_name,
            business_name=payload.business_name,
            sector=payload.business_sector,
            city=payload.city,
            audit_action="auth.register",
            request=request,
            metadata={"verification_required": True},
        )
    except SignupError as exc:
        db.rollback()
        if exc.code in {"email_already_registered", "phone_already_registered"}:
            return _registration_accepted_without_account_change()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    user, business = created.user, created.business

    access_token, expires_in = create_access_token(
        subject=user.id,
        hashed_password=user.hashed_password,
        version=user.auth_token_version,
    )
    db.commit()
    db.refresh(user)

    email_sent = False
    verification_token = None
    if user.email:
        verification_token = _issue_verification_token(user)
        # Le nonce est généré après le commit d’inscription : le persister
        # avant l’envoi, sans transmettre aucune valeur secrète en logs.
        db.commit()
        email_sent = _try_send(
            sender=send_verification_email,
            to=user.email,
            token=verification_token,
        )

    # Le numéro déclaré n'est jamais réputé prouvé. Le code est demandé par le
    # client via /auth/phone/verification/request : un seul chemin d'émission,
    # donc pas de double envoi ni de cooldown involontaire.
    response = {
        "user": UserRead.model_validate(user).model_dump(),
        "business_id": business.id,
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "verification_required": True,
        "verification_email_sent": email_sent,
        "phone_verification_required": bool(user.phone_e164 and not user.phone_verified),
        "phone_verification_channel": "whatsapp" if user.phone_e164 else None,
    }
    # In development, expose the token to keep the local flow usable without email delivery.
    # In production, never expose verification tokens in API responses.
    if _dev_mode() and verification_token:
        response["verification_token"] = verification_token
    if cookie_mode(request):
        set_session_cookies(http_response, token=access_token, expires_in=expires_in)
        response["access_token"] = None
        response["token_type"] = "cookie"
    return response


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_host = _client_ip(request)
    limiter_key = f"{client_host}:{payload.email}"
    if _consume_or_503(login_rate_limiter, limiter_key, db):
        record_audit(
            db,
            action="auth.login",
            resource_type="user",
            request=request,
            status="blocked",
            metadata={"reason": "rate_limited"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please retry later.",
            headers={"Retry-After": str(login_rate_limiter.window_seconds)},
        )

    user = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    password_ok = verify_password(
        payload.password,
        user.hashed_password if user and user.hashed_password else _DUMMY_BCRYPT_HASH,
    )
    if user is None or not user.hashed_password or not password_ok:
        record_audit(
            db,
            action="auth.login",
            resource_type="user",
            resource_id=user.id if user else None,
            actor=None,
            request=request,
            status="failure",
            metadata={"reason": "invalid_credentials"},
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")

    role = user.role.value if isinstance(user.role, UserRole) else str(user.role)
    if role != UserRole.MERCHANT_OWNER.value:
        record_audit(
            db,
            action="auth.login",
            resource_type="user",
            resource_id=user.id,
            actor=user,
            request=request,
            status="denied",
            metadata={"reason": "platform_account_on_merchant_login", "role": role},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform accounts must use the administrative login",
        )

    login_rate_limiter.reset(limiter_key, db=db)
    record_audit(
        db,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        request=request,
    )
    token, expires_in = create_access_token(
        subject=user.id,
        hashed_password=user.hashed_password,
        version=user.auth_token_version,
    )
    db.commit()
    if cookie_mode(request):
        set_session_cookies(response, token=token, expires_in=expires_in)
        return TokenResponse(access_token=None, token_type="cookie", expires_in=expires_in)
    return TokenResponse(access_token=token, token_type="bearer", expires_in=expires_in)


@router.get("/google/config")
def google_oauth_config():
    """Configuration publique du bouton Google (jamais le client secret).

    Les réglages sont relus à chaque demande : ajouter les identifiants dans
    ``.env`` suffit, sans redémarrer le backend.
    """
    s = load_settings()
    enabled = google_oauth_configured(s)
    return {
        "enabled": enabled,
        "client_id": (getattr(s, "google_oauth_client_id", "") or "").strip()
        if enabled
        else "",
        "redirect_uri": (getattr(s, "google_oauth_redirect_uri", "") or "").strip()
        if enabled
        else "",
    }


@router.post("/google", response_model=dict)
def google_login(
    payload: GoogleLoginRequest,
    request: Request,
    http_response: Response,
    db: Session = Depends(get_db),
):
    """Connexion ou création de compte via Google OAuth2 + PKCE.

    Un compte existant doit avoir un e-mail vérifié : sans cela, un compte
    pré-enregistré avec l'adresse d'autrui pourrait être pris par le vrai
    propriétaire de l'adresse, tout en laissant le mot de passe à l'attaquant.
    """
    s = load_settings()
    if not google_oauth_configured(s):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured.",
        )

    configured_redirect = (getattr(s, "google_oauth_redirect_uri", "") or "").strip()
    if payload.redirect_uri.strip() != configured_redirect:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid redirect URI.",
        )

    limiter_key = f"google:{_client_ip(request)}"
    if _consume_or_503(google_login_limiter, limiter_key, db):
        record_audit(
            db,
            action="auth.login",
            resource_type="user",
            request=request,
            status="blocked",
            metadata={"reason": "rate_limited", "method": "google"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Please retry later.",
            headers={"Retry-After": str(google_login_limiter.window_seconds)},
        )

    try:
        identity = exchange_code_for_identity(
            code=payload.code,
            code_verifier=payload.code_verifier,
            redirect_uri=payload.redirect_uri.strip(),
            settings=s,
        )
    except GoogleOAuthError as exc:
        record_audit(
            db,
            action="auth.login",
            resource_type="user",
            request=request,
            status="failure",
            metadata={"reason": exc.reason, "method": "google"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google authentication failed.",
        ) from exc

    email = identity.email
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    created = False

    if user is None:
        if not payload.accept_terms:
            record_audit(
                db,
                action="auth.register",
                resource_type="user",
                request=request,
                status="blocked",
                metadata={"reason": "consent_required", "method": "google"},
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "signup_required",
                    "email": email,
                    "display_name": identity.name,
                },
            )
        try:
            created_account = create_merchant_account(
                db,
                consent_accepted=True,
                email=email,
                hashed_password=None,
                display_name=identity.name or None,
                verified=True,
                audit_action="auth.register.google",
                request=request,
                metadata={"method": "google"},
            )
        except SignupError as exc:
            db.rollback()
            if exc.code != "email_already_registered":
                raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
            # Course entre deux clics : relire le compte créé par l'autre requête.
            user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
            if user is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "signup_required",
                        "email": email,
                        "display_name": identity.name,
                    },
                ) from exc
        else:
            user = created_account.user
            created = True

    if not created:
        if not user.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")
        role = user.role.value if isinstance(user.role, UserRole) else str(user.role)
        if role != UserRole.MERCHANT_OWNER.value:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Platform accounts must use the administrative login",
            )
        if not user.is_verified:
            record_audit(
                db,
                action="auth.login",
                resource_type="user",
                resource_id=user.id,
                actor=user,
                request=request,
                status="denied",
                metadata={"reason": "email_not_verified", "method": "google"},
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"code": "email_verification_required", "email": email},
            )

    token, expires_in = create_access_token(
        subject=user.id,
        hashed_password=user.hashed_password,
        version=user.auth_token_version,
    )
    if not created:
        record_audit(
            db,
            action="auth.login",
            resource_type="user",
            resource_id=user.id,
            actor=user,
            request=request,
            metadata={"method": "google"},
        )
    google_login_limiter.reset(limiter_key, db=db)
    db.commit()

    if cookie_mode(request):
        set_session_cookies(http_response, token=token, expires_in=expires_in)
        return {
            "access_token": None,
            "token_type": "cookie",
            "expires_in": expires_in,
            "created": created,
        }
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "created": created,
    }


@router.post("/verify")
def verify_account(payload: dict, request: Request, db: Session = Depends(get_db)):
    token = payload.get("token") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification token required")
    decoded = _decode_token(token, expected_type="verify")
    user = db.get(User, decoded.get("sub"))
    invalid = HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid verification token")
    if user is None:
        raise invalid
    nonce = decoded.get("nonce")
    email = (user.email or "").strip().lower()
    if (
        not user.is_active
        or user.is_verified
        or not isinstance(nonce, str)
        or not user.verification_nonce
        or nonce != user.verification_nonce
        or decoded.get("email") != email
        or decoded.get("pwd") != password_fingerprint(user.hashed_password)
    ):
        raise invalid
    user.is_verified = True
    user.verified_at = datetime.now(timezone.utc)
    user.verification_nonce = None
    record_audit(
        db,
        action="auth.verify",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        request=request,
    )
    db.commit()
    db.refresh(user)
    return {"status": "verified", "user": UserRead.model_validate(user).model_dump()}


@router.post("/resend-verification")
def resend_verification(payload: dict, request: Request, db: Session = Depends(get_db)):
    email = (payload or {}).get("email") if isinstance(payload, dict) else None
    if not isinstance(email, str) or not email.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email required")
    email = email.strip().lower()

    try:
        blocked = consume_many(
            [
                (resend_verification_cooldown_limiter, email),
                (resend_verification_ip_limiter, _client_ip(request)),
            ],
            db=db,
        )
    except RateLimitUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable.",
        ) from exc
    if blocked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "message": "Verification resend cooldown active. Please retry later.",
                "retry_after_seconds": RESEND_VERIFICATION_COOLDOWN_SECONDS,
            },
            headers={"Retry-After": str(RESEND_VERIFICATION_COOLDOWN_SECONDS)},
        )

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    # Réponse strictement générique : ne jamais révéler si le compte existe,
    # s'il est déjà vérifié ou s'il est désactivé.
    response: dict = {"status": "ok"}
    if user is None or user.is_verified or not user.is_active:
        db.commit()
        return response

    token = _issue_verification_token(user)
    record_audit(
        db,
        action="auth.resend_verification",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        request=request,
        status="success",
    )
    db.commit()
    _try_send(sender=send_verification_email, to=email, token=token)
    if _dev_mode():
        response["verification_token"] = token
    return response


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    """Demande de réinitialisation.

    La réponse est toujours générique afin de ne pas permettre l'énumération
    des comptes, même si l'adresse est inconnue ou désactivée.
    """
    email = payload.email
    client_host = _client_ip(request)
    # La clé inclut l'e-mail : derrière un proxy, l'IP est partagée et un
    # plafond par IP seule bloquerait tous les commerçants à la fois.
    ip_key = f"reset:{client_host}:{email}"
    try:
        blocked = consume_many(
            [
                (reset_request_ip_limiter, ip_key),
                (reset_request_cooldown_limiter, email),
            ],
            db=db,
        )
    except RateLimitUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable.",
        ) from exc
    if blocked:
        db.commit()
        return {"status": "ok"}

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None or not user.is_active or not user.hashed_password:
        db.commit()
        return {"status": "ok"}

    token = _issue_reset_token(user)
    record_audit(
        db,
        action="auth.password_reset_requested",
        resource_type="user",
        resource_id=user.id,
        actor=None,
        request=request,
        status="success",
    )
    db.commit()
    _try_send(sender=send_password_reset_email, to=email, token=token)
    return {"status": "ok"}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    decoded = _decode_token(payload.token, expected_type="reset")
    user = db.get(User, decoded.get("sub"))
    # Même message pour token invalide, expiré, déjà utilisé ou compte inactif.
    generic_error = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Invalid or expired reset token",
    )
    if user is None or not user.is_active or not user.hashed_password:
        raise generic_error
    if decoded.get("pwd") != password_fingerprint(user.hashed_password):
        raise generic_error

    user.hashed_password = hash_password(payload.new_password)
    user.auth_token_version += 1
    record_audit(
        db,
        action="auth.password_reset",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        request=request,
        status="success",
    )
    db.commit()
    return {"status": "ok"}


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Révoque toutes les sessions marchands, puis le frontend efface son token."""
    current_user.auth_token_version += 1
    record_audit(
        db,
        action="auth.logout",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
    )
    db.commit()
    clear_session_cookies(response)
    return {"status": "ok"}


@router.get("/me", response_model=AuthMeResponse)
def me(current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    return AuthMeResponse(
        user=UserRead.model_validate(current_user),
        business_ids=get_user_business_ids(db, current_user),
    )


@router.patch("/me/preferences")
def update_my_preferences(
    payload: PreferencesUpdate,
    request: Request,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Met à jour les préférences réellement utilisées par l'assistant.

    Une langue reconnue mais non validée (Mina) peut être enregistrée pour
    mesurer la demande, mais la réponse indique explicitement son statut. Le
    français reste la langue de référence des aperçus financiers.
    """
    if payload.display_name is None and payload.preferred_locale is None:
        raise HTTPException(status_code=400, detail="No preference to update")

    changed: list[str] = []
    if payload.display_name is not None:
        display_name = payload.display_name.strip()
        if not display_name:
            raise HTTPException(status_code=400, detail="Display name cannot be empty")
        if current_user.display_name != display_name:
            current_user.display_name = display_name
            changed.append("display_name")

    if payload.preferred_locale is not None:
        locale = normalize_preferred_locale(payload.preferred_locale)
        if locale is None:
            raise HTTPException(
                status_code=400,
                detail="Unsupported locale. Use fr, en, ewe or mina.",
            )
        if current_user.preferred_locale != locale:
            current_user.preferred_locale = locale
            changed.append("preferred_locale")

    if changed:
        record_audit(
            db,
            action="merchant.preferences.updated",
            resource_type="user",
            resource_id=current_user.id,
            actor=current_user,
            request=request,
            status="success",
            metadata={"fields": changed},
        )
    db.commit()
    db.refresh(current_user)
    locale = normalize_locale(current_user.preferred_locale) or "fr"
    return {
        "user": UserRead.model_validate(current_user).model_dump(),
        "language_status": locale_status(locale),
        "validated_locales": ["fr"],
        "foundation_locales": ["en"],
    }


# --- Phase 2 : preuve de possession du numéro -------------------------------
#
# Le numéro est délivré par WhatsApp. Le code n'est jamais stocké en clair ni
# journalisé. Une preuve WhatsApp n'est pas une preuve indépendante : elle est
# enregistrée comme telle et ne permet jamais de récupérer un compte Web
# existant dont l'e-mail n'est pas prouvé.


@router.post("/phone/verification/request")
async def request_phone_verification(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    provider: MessagingProvider = Depends(get_phone_verification_provider),
):
    settings = get_settings()
    try:
        issued = otp_service.request_otp(
            db,
            user=current_user,
            channel=CHANNEL_WHATSAPP,
            purpose=PURPOSE_VERIFY_CHANNEL,
            destination=current_user.phone_e164,
            ip=_client_ip(request),
        )
    except OtpRateLimitError as exc:
        db.rollback()
        _raise_otp_http(exc)
    except OtpError as exc:
        db.rollback()
        _raise_otp_http(exc)

    try:
        await _deliver_whatsapp_code(
            issued,
            destination=current_user.phone_e164 or "",
            provider=provider,
            settings=settings,
        )
    except Exception:  # noqa: BLE001 - aucun détail fournisseur ne doit fuiter
        # Le code n'a pas été délivré : on l'annule et on conserve les compteurs
        # de limitation déjà consommés.
        otp_service.cancel_otp(db, verification_id=issued.verification_id, user_id=current_user.id)
        db.commit()
        logger.warning(
            "Phone verification delivery failed (user=%s, provider=%s)",
            current_user.id,
            type(provider).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Verification message could not be sent.",
        ) from None

    record_audit(
        db,
        action="phone.verification.requested",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        metadata={
            "purpose": PURPOSE_VERIFY_CHANNEL,
            "channel": CHANNEL_WHATSAPP,
            "phone": otp_service.mask_destination(
                CHANNEL_WHATSAPP, current_user.phone_e164
            ),
        },
    )
    db.commit()
    # Le simulateur ne délivre aucun message réel : ne jamais annoncer "sent".
    simulated = isinstance(provider, SimulatedWhatsAppProvider)
    response = {
        "status": "simulated" if simulated else "sent",
        "expires_in": issued.expires_in,
    }
    # Exposition uniquement sur drapeau explicite et hors production/staging.
    if phone_code_exposure_allowed(settings):
        response["code"] = issued.code
    return response


@router.post("/phone/verification/confirm")
def confirm_phone_verification(
    payload: PhoneVerificationConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    try:
        otp_service.confirm_otp(
            db,
            user=current_user,
            channel=CHANNEL_WHATSAPP,
            code=payload.code,
            purpose=PURPOSE_VERIFY_CHANNEL,
            ip=_client_ip(request),
        )
        otp_service.mark_channel_verified(
            db, user=current_user, channel=CHANNEL_WHATSAPP, purpose=PURPOSE_VERIFY_CHANNEL
        )
    except OtpRateLimitError as exc:
        # Conserver le compteur de tentatives malgré l'échec.
        db.commit()
        _raise_otp_http(exc)
    except OtpError as exc:
        db.commit()
        _raise_otp_http(exc)

    record_audit(
        db,
        action="phone.verified",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        metadata={
            "method": current_user.phone_verification_method,
            "purpose": PURPOSE_VERIFY_CHANNEL,
            "phone": otp_service.mask_destination(
                CHANNEL_WHATSAPP, current_user.phone_e164
            ),
        },
    )
    record_audit(
        db,
        action="phone.verification.completed",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        metadata={"method": current_user.phone_verification_method},
    )
    db.commit()
    db.refresh(current_user)
    return {
        "phone_verified": True,
        "phone_verification_method": current_user.phone_verification_method,
    }


# --- Connexion sans mot de passe : numéro prouvé + OTP WhatsApp -------------
#
# Un commerçant WhatsApp-first n'a ni e-mail ni mot de passe. La connexion
# repose sur la possession du numéro, prouvée par un code à usage unique.
# Aucune réponse ne révèle si un numéro possède un compte.


def _find_user_by_phone(db: Session, phone_e164: str) -> User | None:
    return db.execute(select(User).where(User.phone_e164 == phone_e164)).scalar_one_or_none()


def _client_ip(request: Request) -> str:
    """IP réelle du client, y compris derrière le proxy de production."""
    return resolve_client_ip(
        getattr(getattr(request, "client", None), "host", None),
        request.headers.get("x-forwarded-for"),
        get_settings().forwarded_allow_ips,
    )


@router.post("/otp/request")
async def request_login_otp(
    payload: OtpRequest,
    request: Request,
    db: Session = Depends(get_db),
    provider: MessagingProvider = Depends(get_phone_verification_provider),
):
    settings = get_settings()
    phone_e164 = _canonical_phone_or_400(payload.phone_number)
    response = {
        "status": "accepted",
        "message": OTP_REQUEST_ACCEPTED,
        "expires_in": otp_service.TTL_SECONDS,
    }

    limiter_key = f"{_client_ip(request)}:{phone_e164}"
    if _consume_or_503(otp_request_limiter, limiter_key, db):
        db.commit()
        return response

    user = _find_user_by_phone(db, phone_e164)
    if user is None or not user.is_active:
        db.commit()
        return response

    role = user.role.value if isinstance(user.role, UserRole) else str(user.role)
    if role != UserRole.MERCHANT_OWNER.value:
        db.commit()
        return response

    try:
        issued = otp_service.request_otp(
            db,
            user=user,
            channel=CHANNEL_WHATSAPP,
            purpose=PURPOSE_LOGIN,
            destination=phone_e164,
            ip=_client_ip(request),
        )
    except OtpError:
        # Réponse identique à un numéro inconnu : aucune énumération.
        db.rollback()
        return response

    try:
        await _deliver_whatsapp_code(
            issued, destination=phone_e164, provider=provider, settings=settings
        )
    except Exception:  # noqa: BLE001
        otp_service.cancel_otp(db, verification_id=issued.verification_id, user_id=user.id)
        db.commit()
        logger.warning(
            "Login OTP delivery failed (user=%s, provider=%s)",
            user.id,
            type(provider).__name__,
        )
        return response

    db.commit()
    # Exposition locale explicite uniquement ; jamais en staging/production.
    if phone_code_exposure_allowed(settings):
        response["code"] = issued.code
    return response


@router.post("/otp/verify")
def verify_login_otp(
    payload: OtpVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    phone_e164 = _canonical_phone_or_400(payload.phone_number)
    limiter_key = f"{_client_ip(request)}:{phone_e164}"
    if _consume_or_503(otp_verify_limiter, limiter_key, db):
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de tentatives. Réessayez plus tard.",
            headers={"Retry-After": "3600"},
        )

    user = _find_user_by_phone(db, phone_e164)
    if user is None or not user.is_active:
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=GENERIC_OTP_INVALID)

    role = user.role.value if isinstance(user.role, UserRole) else str(user.role)
    if role != UserRole.MERCHANT_OWNER.value:
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Utilisez l'espace d'administration pour ce compte.",
        )

    try:
        # purpose=login : confirme le code sans jamais marquer le téléphone vérifié.
        otp_service.confirm_otp(
            db,
            user=user,
            channel=CHANNEL_WHATSAPP,
            code=payload.code,
            purpose=PURPOSE_LOGIN,
            ip=_client_ip(request),
        )
    except OtpRateLimitError as exc:
        db.commit()
        _raise_otp_http(exc)
    except OtpError as exc:
        # Conserver le compteur de tentatives malgré l'échec.
        db.commit()
        _raise_otp_http(exc)

    token, expires_in = create_access_token(
        subject=user.id,
        hashed_password=user.hashed_password,
        version=user.auth_token_version,
    )
    record_audit(
        db,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        request=request,
        metadata={"method": "phone_otp"},
    )
    db.commit()
    db.refresh(user)
    payload_out = {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": UserRead.model_validate(user).model_dump(),
        "business_ids": get_user_business_ids(db, user),
    }
    if cookie_mode(request):
        set_session_cookies(response, token=token, expires_in=expires_in)
        payload_out["access_token"] = None
        payload_out["token_type"] = "cookie"
    return payload_out


# --- Changement d'e-mail / de numéro ---------------------------------------


@router.post("/phone/change/request")
async def request_phone_change(
    payload: OtpRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    provider: MessagingProvider = Depends(get_phone_verification_provider),
):
    settings = get_settings()
    phone_e164 = _canonical_phone_or_400(payload.phone_number)
    if phone_e164 == current_user.phone_e164:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ce numéro est déjà celui de votre compte.",
        )

    limiter_key = f"phone-change:{_client_ip(request)}:{current_user.id}"
    if _consume_or_503(otp_request_limiter, limiter_key, db):
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de demandes. Réessayez plus tard.",
            headers={"Retry-After": "3600"},
        )

    # Réponse identique si le numéro est disponible ou déjà utilisé : un
    # utilisateur authentifié ne doit pas pouvoir énumérer les comptes.
    generic = {
        "status": "accepted",
        "message": "Si ce numéro est disponible, un code de vérification a été envoyé.",
    }
    if _phone_already_used(db, phone_e164):
        db.commit()
        return generic

    current_user.pending_phone = phone_e164
    db.flush()
    try:
        issued = otp_service.request_otp(
            db,
            user=current_user,
            channel=CHANNEL_WHATSAPP,
            purpose=PURPOSE_CHANGE_PHONE,
            destination=phone_e164,
            ip=_client_ip(request),
        )
    except OtpRateLimitError as exc:
        db.rollback()
        _raise_otp_http(exc)
    except OtpError as exc:
        db.rollback()
        _raise_otp_http(exc)

    try:
        await _deliver_whatsapp_code(
            issued, destination=phone_e164, provider=provider, settings=settings
        )
    except Exception:  # noqa: BLE001
        current_user.pending_phone = None
        otp_service.cancel_otp(db, verification_id=issued.verification_id, user_id=current_user.id)
        db.commit()
        logger.warning(
            "Phone change delivery failed (user=%s, provider=%s)",
            current_user.id,
            type(provider).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Le message de vérification n'a pas pu être envoyé.",
        ) from None

    record_audit(
        db,
        action="auth.phone_change.requested",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        metadata={"new_phone_suffix": phone_e164[-3:]},
    )
    db.commit()
    if phone_code_exposure_allowed(settings):
        generic["code"] = issued.code
    return generic


@router.post("/phone/change/confirm")
def confirm_phone_change(
    payload: PhoneChangeConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    phone_e164 = _canonical_phone_or_400(payload.phone_number)
    pending = otp_service.normalize_destination(
        CHANNEL_WHATSAPP, getattr(current_user, "pending_phone", None)
    )
    if not pending or pending != phone_e164:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=GENERIC_OTP_INVALID)

    try:
        otp_service.confirm_otp(
            db,
            user=current_user,
            channel=CHANNEL_WHATSAPP,
            code=payload.code,
            purpose=PURPOSE_CHANGE_PHONE,
            ip=_client_ip(request),
        )
        otp_service.apply_phone_change(db, user=current_user)
    except OtpRateLimitError as exc:
        db.commit()
        _raise_otp_http(exc)
    except OtpError as exc:
        # Le code est consommé et les tentatives sont persistées, mais l'ancien
        # numéro reste actif tant que la preuve du nouveau n'est pas complète.
        db.commit()
        _raise_otp_http(exc)

    record_audit(
        db,
        action="auth.phone_change.completed",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        metadata={"new_phone_suffix": phone_e164[-3:]},
    )
    db.commit()
    db.refresh(current_user)
    return {
        "phone_number": current_user.phone_number,
        "phone_verified": current_user.phone_verified,
    }


@router.post("/email/change")
async def change_email(
    payload: EmailChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Demande de changement d'e-mail en deux phases.

    L'ancienne adresse reste active et vérifiée jusqu'à validation du code
    envoyé à la nouvelle adresse. Aucune réponse ne révèle si l'adresse est
    déjà utilisée par un autre compte.
    """
    if current_user.hashed_password:
        if not payload.password or not verify_password(payload.password, current_user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Mot de passe incorrect.",
            )
    elif not current_user.phone_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Prouvez d'abord votre numéro avant de modifier l'e-mail.",
        )

    settings = get_settings()
    limiter_key = f"email-change:{_client_ip(request)}:{current_user.id}"
    if _consume_or_503(otp_request_limiter, limiter_key, db):
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de demandes. Réessayez plus tard.",
            headers={"Retry-After": "3600"},
        )

    generic = {
        "status": "accepted",
        "message": "Si cette adresse est disponible, un code de vérification a été envoyé.",
    }
    new_email = payload.email.strip().lower()
    if (current_user.email or "").strip().lower() == new_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cette adresse est déjà celle de votre compte.",
        )
    existing = db.execute(
        select(User.id).where(User.email == new_email, User.id != current_user.id)
    ).scalar_one_or_none()
    if existing is not None:
        db.commit()
        return generic

    current_user.pending_email = new_email
    db.flush()
    try:
        issued = otp_service.request_otp(
            db,
            user=current_user,
            channel=CHANNEL_EMAIL,
            purpose=PURPOSE_CHANGE_EMAIL,
            destination=new_email,
            ip=_client_ip(request),
        )
    except OtpRateLimitError as exc:
        db.rollback()
        _raise_otp_http(exc)
    except OtpError as exc:
        db.rollback()
        _raise_otp_http(exc)

    try:
        await deliver_otp(issued, destination=new_email, settings=settings)
    except Exception:  # noqa: BLE001 - aucun détail fournisseur ne doit fuiter
        current_user.pending_email = None
        otp_service.cancel_otp(db, verification_id=issued.verification_id, user_id=current_user.id)
        db.commit()
        logger.warning("Email change delivery failed (user=%s).", current_user.id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Le message de vérification n'a pas pu être envoyé.",
        ) from None

    record_audit(
        db,
        action="auth.email_change.requested",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        metadata={"email_change": "pending"},
    )
    db.commit()
    generic["expires_in"] = issued.expires_in
    # Exposition locale explicite uniquement ; jamais en staging/production.
    if phone_code_exposure_allowed(settings):
        generic["code"] = issued.code
    return generic


@router.post("/email/change/confirm")
def confirm_email_change(
    payload: EmailChangeConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    new_email = otp_service.normalize_destination(CHANNEL_EMAIL, payload.email)
    pending = otp_service.normalize_destination(
        CHANNEL_EMAIL, getattr(current_user, "pending_email", None)
    )
    if not new_email or not pending or new_email != pending:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=GENERIC_OTP_INVALID)

    try:
        otp_service.confirm_otp(
            db,
            user=current_user,
            channel=CHANNEL_EMAIL,
            code=payload.code,
            purpose=PURPOSE_CHANGE_EMAIL,
            ip=_client_ip(request),
        )
        otp_service.apply_email_change(db, user=current_user)
    except OtpRateLimitError as exc:
        db.commit()
        _raise_otp_http(exc)
    except OtpError as exc:
        # Ancienne adresse conservée tant que la nouvelle n'est pas prouvée.
        db.commit()
        _raise_otp_http(exc)

    record_audit(
        db,
        action="auth.email_change.completed",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        metadata={"email_change": "completed"},
    )
    db.commit()
    db.refresh(current_user)
    return {
        "email": current_user.email,
        "is_verified": current_user.is_verified,
    }
