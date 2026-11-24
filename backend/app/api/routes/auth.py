import logging
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user, get_db
from app.core.config import get_settings
from app.core.rate_limit import LoginRateLimiter
from app.core.security import (
    create_access_token,
    hash_password,
    password_fingerprint,
    verify_password,
)
from app.models.enums import UserRole
from app.models.merchant import Business, User
from app.schemas.auth import (
    AuthMeResponse,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserRead,
)
from app.services.audit_service import record_audit
from app.services.authorization_service import get_user_business_ids
from app.services.email_service import (
    EmailDeliveryError,
    send_password_reset_email,
    send_verification_email,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

_settings = get_settings()
login_rate_limiter = LoginRateLimiter(
    max_attempts=_settings.auth_login_max_attempts,
    window_seconds=_settings.auth_login_window_seconds,
)
_resend_verification_last_sent: dict[str, datetime] = {}
_reset_request_last_sent: dict[str, datetime] = {}
RESEND_VERIFICATION_COOLDOWN_SECONDS = 60
RESET_REQUEST_COOLDOWN_SECONDS = 60
reset_request_ip_limiter = LoginRateLimiter(max_attempts=10, window_seconds=3600)


def _issue_verification_token(user_id: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.verification_token_ttl_hours)).timestamp()),
        "type": "verify",
    }
    return jwt.encode(payload, settings.auth_secret_key, algorithm=settings.auth_algorithm)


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
    return jwt.encode(payload, settings.auth_secret_key, algorithm=settings.auth_algorithm)


def _decode_token(token: str, *, expected_type: str) -> dict:
    settings = get_settings()
    label = "verification" if expected_type == "verify" else "reset"
    try:
        decoded = jwt.decode(
            token,
            settings.auth_secret_key,
            algorithms=[settings.auth_algorithm],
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


@router.post("/register", response_model=dict)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    existing_email = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if existing_email is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    if payload.phone_number:
        existing_phone = db.execute(select(User).where(User.phone_number == payload.phone_number)).scalar_one_or_none()
        if existing_phone is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phone number already registered")

    user = User(
        email=payload.email,
        phone_number=payload.phone_number,
        hashed_password=hash_password(payload.password),
        display_name=payload.display_name,
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    db.flush()

    business_name = payload.business_name or (
        f"Commerce de {payload.display_name}" if payload.display_name else "Mon commerce"
    )
    business = Business(owner_user_id=user.id, name=business_name)
    db.add(business)
    db.flush()

    record_audit(
        db,
        action="auth.register",
        resource_type="user",
        resource_id=user.id,
        business_id=business.id,
        actor=user,
        request=request,
        metadata={"verification_required": True},
    )

    verification_token = _issue_verification_token(user.id)
    access_token, expires_in = create_access_token(
        subject=user.id,
        hashed_password=user.hashed_password,
    )
    db.commit()
    db.refresh(user)

    email_sent = _try_send(
        sender=send_verification_email,
        to=user.email or "",
        token=verification_token,
    )

    response = {
        "user": UserRead.model_validate(user).model_dump(),
        "business_id": business.id,
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "verification_required": True,
        "verification_email_sent": email_sent,
    }
    # In development, expose the token to keep the local flow usable without email delivery.
    # In production, never expose verification tokens in API responses.
    if _dev_mode():
        response["verification_token"] = verification_token
    return response


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    client_host = getattr(getattr(request, "client", None), "host", None) or "unknown"
    limiter_key = f"{client_host}:{payload.email}"
    if login_rate_limiter.is_blocked(limiter_key):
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
    if user is None or not user.hashed_password or not verify_password(payload.password, user.hashed_password):
        login_rate_limiter.record_failure(limiter_key)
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
        login_rate_limiter.record_failure(limiter_key)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")

    login_rate_limiter.reset(limiter_key)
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
    )
    db.commit()
    return TokenResponse(access_token=token, token_type="bearer", expires_in=expires_in)


@router.post("/verify")
def verify_account(payload: dict, request: Request, db: Session = Depends(get_db)):
    token = payload.get("token") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification token required")
    decoded = _decode_token(token, expected_type="verify")
    user = db.get(User, decoded.get("sub"))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not user.is_verified:
        user.is_verified = True
        user.verified_at = datetime.now(timezone.utc)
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

    now = datetime.now(timezone.utc)
    last = _resend_verification_last_sent.get(email)
    if last and (now - last).total_seconds() < RESEND_VERIFICATION_COOLDOWN_SECONDS:
        retry_after = max(1, int(RESEND_VERIFICATION_COOLDOWN_SECONDS - (now - last).total_seconds()))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "message": "Verification resend cooldown active. Please retry later.",
                "retry_after_seconds": retry_after,
            },
            headers={"Retry-After": str(retry_after)},
        )

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    _resend_verification_last_sent[email] = now
    # Réponse strictement générique : ne jamais révéler si le compte existe,
    # s'il est déjà vérifié ou s'il est désactivé.
    response: dict = {"status": "ok"}
    if user is None or user.is_verified or not user.is_active:
        return response

    token = _issue_verification_token(user.id)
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
    client_host = getattr(getattr(request, "client", None), "host", None) or "unknown"
    ip_key = f"reset:{client_host}"
    now = datetime.now(timezone.utc)

    if reset_request_ip_limiter.is_blocked(ip_key):
        return {"status": "ok"}
    reset_request_ip_limiter.record_failure(ip_key)

    last = _reset_request_last_sent.get(email)
    if last and (now - last).total_seconds() < RESET_REQUEST_COOLDOWN_SECONDS:
        return {"status": "ok"}
    _reset_request_last_sent[email] = now

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None or not user.is_active or not user.hashed_password:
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


@router.get("/me", response_model=AuthMeResponse)
def me(current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    return AuthMeResponse(
        user=UserRead.model_validate(current_user),
        business_ids=get_user_business_ids(db, current_user),
    )
