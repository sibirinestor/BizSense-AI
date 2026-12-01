from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin_user, get_db
from app.core.client_ip import resolve_client_ip
from app.core.config import PRODUCTION_ENVS, get_settings
from app.core.mfa import (
    consume_recovery_code,
    encode_recovery_hashes,
    generate_recovery_codes,
    generate_secret,
    provisioning_uri,
    verify_totp,
)
from app.core.rate_limit import SharedRateLimiter
from app.core.security import (
    AuthError,
    create_admin_access_token,
    create_admin_enrollment_token,
    create_admin_mfa_activation_token,
    decode_admin_access_token,
    decode_admin_enrollment_token,
    decode_admin_mfa_activation_token,
    verify_password,
)
from app.core.session_cookies import clear_session_cookies, cookie_mode, set_session_cookies
from app.models.enums import UserRole
from app.models.merchant import User
from app.services.admin_permission_service import (
    effective_permissions,
    revoke_admin_sessions,
)
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin/auth", tags=["admin-auth"])

_settings = get_settings()
admin_login_limiter = SharedRateLimiter(
    max_attempts=_settings.auth_login_max_attempts,
    window_seconds=_settings.auth_login_window_seconds,
    prefix="admin-login",
)
admin_mfa_limiter = SharedRateLimiter(max_attempts=10, window_seconds=300, prefix="admin-mfa")
_bearer_scheme = HTTPBearer(auto_error=False)


class AdminLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)
    mfa_code: str | None = Field(default=None, max_length=64)


class MfaCodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=6, max_length=64)


class MfaSetupRequest(BaseModel):
    """Réauthentification obligatoire avant toute configuration MFA.

    ``password`` est exigée pour une session administrative complète. Lors de
    l'enrôlement initial en production, le jeton restreint a déjà été délivré
    après vérification du mot de passe : le mot de passe n'est donc pas
    redemandé. ``code`` est exigé si un facteur actif existe déjà.
    """

    model_config = ConfigDict(extra="forbid")

    password: str | None = Field(default=None, min_length=1, max_length=255)
    code: str | None = Field(default=None, min_length=6, max_length=64)


class MfaActivateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activation_token: str = Field(..., min_length=16, max_length=4096)
    code: str = Field(..., min_length=6, max_length=64)


class MfaActivationResponse(BaseModel):
    enabled: bool
    recovery_codes: list[str]
    access_token: str | None = None
    token_type: str = "admin_access"
    expires_in: int = 0
    role: str


class AdminTokenResponse(BaseModel):
    access_token: str | None = None
    token_type: str = "admin_access"
    expires_in: int
    role: str
    mfa_enrollment_required: bool = False
    enrollment_token: str | None = None
    mfa_enrollment_expires_in: int | None = None


class AdminMeResponse(BaseModel):
    id: str
    email: str | None
    display_name: str | None
    role: str
    is_active: bool
    permissions: list[str]
    mfa_enabled: bool = False


def _client_ip(request: Request) -> str:
    return resolve_client_ip(
        getattr(getattr(request, "client", None), "host", None),
        request.headers.get("x-forwarded-for"),
        get_settings().forwarded_allow_ips,
    )


def _admin_mfa_required() -> bool:
    settings = get_settings()
    env = (settings.app_env or "").strip().lower()
    return env in PRODUCTION_ENVS and bool(settings.admin_mfa_required_in_production)


def _role_name(user: User) -> str:
    return user.role.value if isinstance(user.role, UserRole) else str(user.role)


def _audit_mfa_failure(db: Session, user: User, request: Request, reason: str) -> None:
    record_audit(
        db,
        action="admin.mfa.reauth",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        request=request,
        status="failure",
        metadata={"reason": reason},
    )
    db.commit()


def _require_password(user: User, password: str | None, request: Request, db: Session) -> None:
    if not password or not user.hashed_password or not verify_password(password, user.hashed_password):
        _audit_mfa_failure(db, user, request, "invalid_password")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Réauthentification requise.",
        )


def _verify_admin_mfa(
    db: Session,
    user: User,
    code: str | None,
    request: Request,
    limiter_key: str,
) -> None:
    if admin_mfa_limiter.is_blocked(limiter_key):
        record_audit(
            db,
            action="admin.mfa",
            resource_type="user",
            resource_id=user.id,
            actor=user,
            request=request,
            status="blocked",
            metadata={"reason": "rate_limited"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de tentatives de code MFA. Réessayez plus tard.",
            headers={"Retry-After": str(admin_mfa_limiter.window_seconds)},
        )

    valid = False
    if code and user.mfa_secret and verify_totp(user.mfa_secret, code):
        valid = True
    elif code:
        valid, new_payload = consume_recovery_code(user.mfa_recovery_codes_json, code)
        if valid:
            user.mfa_recovery_codes_json = new_payload

    if not valid:
        admin_mfa_limiter.record_failure(limiter_key)
        record_audit(
            db,
            action="admin.mfa",
            resource_type="user",
            resource_id=user.id,
            actor=user,
            request=request,
            status="failure",
            metadata={"reason": "invalid_code"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Code de vérification invalide",
        )

    admin_mfa_limiter.reset(limiter_key, db=db)


def _admin_user_from_payload(db: Session, payload: dict) -> User:
    user = db.get(User, payload.get("sub"))
    if user is None or _role_name(user) == UserRole.MERCHANT_OWNER.value or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
        )
    return user


def get_admin_mfa_setup_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> tuple[User, str]:
    """Accepte une session admin complète ou un jeton d'enrôlement restreint.

    Le second ne peut servir qu'à configurer la MFA, jamais à appeler une route
    d'administration. Un compte déjà protégé refuse l'enrôlement.
    """
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = credentials.credentials
    try:
        payload = decode_admin_access_token(token)
        user = _admin_user_from_payload(db, payload)
        if payload.get("ver") != user.admin_token_version:
            raise HTTPException(status_code=401, detail="Administrative session revoked")
        return user, "admin"
    except AuthError:
        pass
    try:
        payload = decode_admin_enrollment_token(token)
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    user = _admin_user_from_payload(db, payload)
    if getattr(user, "mfa_enabled", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La MFA est déjà activée sur ce compte.",
        )
    return user, "enrollment"


def _activate_pending_mfa(db: Session, user: User, code: str, request: Request) -> tuple[list[str], str, int]:
    pending = user.mfa_pending_secret
    if not pending:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Aucune configuration MFA en attente.",
        )
    limiter_key = f"admin-mfa-activate:{user.id}"
    if admin_mfa_limiter.is_blocked(limiter_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de tentatives de code MFA. Réessayez plus tard.",
        )
    if not verify_totp(pending, code):
        admin_mfa_limiter.record_failure(limiter_key)
        record_audit(
            db,
            action="admin.mfa.activate",
            resource_type="user",
            resource_id=user.id,
            actor=user,
            request=request,
            status="failure",
            metadata={"reason": "invalid_code"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Code de vérification invalide",
        )

    recovery_codes = generate_recovery_codes()
    user.mfa_secret = pending
    user.mfa_pending_secret = None
    user.mfa_enabled = True
    user.mfa_recovery_codes_json = encode_recovery_hashes(recovery_codes)
    revoke_admin_sessions(db, user=user, actor=user)
    token, expires_in = create_admin_access_token(
        subject=user.id,
        version=user.admin_token_version,
        hashed_password=user.hashed_password,
    )
    admin_mfa_limiter.reset(limiter_key, db=db)
    record_audit(
        db,
        action="admin.mfa.activated",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        request=request,
        status="success",
    )
    db.commit()
    return recovery_codes, token, expires_in


@router.post("/login", response_model=AdminTokenResponse)
def admin_login(
    payload: AdminLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email = payload.email.strip().lower()
    client_host = _client_ip(request)
    limiter_key = f"admin:{client_host}:{email}"

    if admin_login_limiter.is_blocked(limiter_key):
        record_audit(
            db,
            action="admin.login",
            resource_type="user",
            actor_role="system",
            request=request,
            status="blocked",
            metadata={"reason": "rate_limited"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many administrative login attempts. Please retry later.",
            headers={"Retry-After": str(admin_login_limiter.window_seconds)},
        )

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    invalid = (
        user is None
        or not user.hashed_password
        or not verify_password(payload.password, user.hashed_password)
    )
    if invalid:
        admin_login_limiter.record_failure(limiter_key)
        record_audit(
            db,
            action="admin.login",
            resource_type="user",
            resource_id=user.id if user else None,
            actor_role="system",
            request=request,
            status="failure",
            metadata={"reason": "invalid_credentials"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    role = _role_name(user)
    if role == UserRole.MERCHANT_OWNER.value or not user.is_active:
        admin_login_limiter.record_failure(limiter_key)
        record_audit(
            db,
            action="admin.login",
            resource_type="user",
            resource_id=user.id,
            actor=user,
            request=request,
            status="denied",
            metadata={"reason": "not_eligible"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if getattr(user, "mfa_enabled", False):
        _verify_admin_mfa(db, user, payload.mfa_code, request, f"admin-mfa:{user.id}")
    elif _admin_mfa_required():
        enrollment_token, enrollment_ttl = create_admin_enrollment_token(user.id)
        admin_login_limiter.reset(limiter_key, db=db)
        record_audit(
            db,
            action="admin.mfa.enrollment_required",
            resource_type="user",
            resource_id=user.id,
            actor=user,
            request=request,
            status="denied",
            metadata={"reason": "mfa_not_enrolled"},
        )
        db.commit()
        return AdminTokenResponse(
            access_token=None,
            token_type="admin_mfa_enrollment",
            expires_in=0,
            role=role,
            mfa_enrollment_required=True,
            enrollment_token=enrollment_token,
            mfa_enrollment_expires_in=enrollment_ttl,
        )

    token, expires_in = create_admin_access_token(
        subject=user.id,
        version=user.admin_token_version,
        hashed_password=user.hashed_password,
    )
    admin_login_limiter.reset(limiter_key, db=db)
    record_audit(
        db,
        action="admin.login",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        request=request,
    )
    db.commit()
    if cookie_mode(request):
        set_session_cookies(response, token=token, expires_in=expires_in, admin=True)
        return AdminTokenResponse(
            access_token=None,
            token_type="admin_access",
            expires_in=expires_in,
            role=role,
        )
    return AdminTokenResponse(
        access_token=token,
        token_type="admin_access",
        expires_in=expires_in,
        role=role,
    )


@router.post("/mfa/setup")
def admin_mfa_setup(
    payload: MfaSetupRequest,
    request: Request,
    actor: tuple[User, str] = Depends(get_admin_mfa_setup_actor),
    db: Session = Depends(get_db),
):
    current_user, actor_type = actor
    if actor_type == "admin":
        _require_password(current_user, payload.password, request, db)
        if getattr(current_user, "mfa_enabled", False):
            if not payload.code:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Code de vérification requis.",
                )
            _verify_admin_mfa(db, current_user, payload.code, request, f"admin-mfa:{current_user.id}")
    elif getattr(current_user, "mfa_enabled", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La MFA est déjà activée sur ce compte.",
        )

    secret = generate_secret()
    current_user.mfa_pending_secret = secret
    # Une rotation invalide immédiatement les sessions existantes ; le secret
    # actif reste accepté jusqu'à la preuve du nouveau code.
    if getattr(current_user, "mfa_enabled", False):
        revoke_admin_sessions(db, user=current_user, actor=current_user)
    record_audit(
        db,
        action="admin.mfa.setup",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        status="success",
    )
    db.commit()
    activation_token, activation_ttl = create_admin_mfa_activation_token(current_user.id)
    return {
        "secret": secret,
        "provisioning_uri": provisioning_uri(secret, current_user.email or current_user.id),
        "enabled": False,
        "activation_token": activation_token,
        "activation_expires_in": activation_ttl,
    }


@router.post("/mfa/activate", response_model=MfaActivationResponse)
def admin_mfa_activate(
    payload: MfaActivateRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    try:
        decoded = decode_admin_mfa_activation_token(payload.activation_token)
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton d'activation invalide ou expiré.",
        ) from exc
    user = _admin_user_from_payload(db, decoded)
    recovery_codes, token, expires_in = _activate_pending_mfa(db, user, payload.code, request)
    if cookie_mode(request):
        set_session_cookies(response, token=token, expires_in=expires_in, admin=True)
        token = None
    return MfaActivationResponse(
        enabled=True,
        recovery_codes=recovery_codes,
        access_token=token,
        expires_in=expires_in,
        role=_role_name(user),
    )


@router.post("/mfa/enable")
def admin_mfa_enable(
    payload: MfaCodeRequest,
    request: Request,
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Finalise une configuration commencée avec une session admin valide."""
    recovery_codes, _, _ = _activate_pending_mfa(db, current_user, payload.code, request)
    return {"enabled": True, "recovery_codes": recovery_codes}


@router.post("/mfa/disable")
def admin_mfa_disable(
    payload: MfaCodeRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    if not getattr(current_user, "mfa_enabled", False):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="MFA n’est pas activée sur ce compte.")
    _verify_admin_mfa(db, current_user, payload.code, request, f"admin-mfa-disable:{current_user.id}")
    current_user.mfa_enabled = False
    current_user.mfa_secret = None
    current_user.mfa_pending_secret = None
    current_user.mfa_recovery_codes_json = None
    revoke_admin_sessions(db, user=current_user, actor=current_user)
    record_audit(
        db,
        action="admin.mfa.disabled",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        status="success",
    )
    db.commit()
    clear_session_cookies(response, admin=True)
    return {"enabled": False}


@router.post("/logout")
def admin_logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    revoke_admin_sessions(db, user=current_user, actor=current_user)
    db.commit()
    clear_session_cookies(response, admin=True)
    return {"ok": True}


@router.get("/me", response_model=AdminMeResponse)
def admin_me(
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    permissions = effective_permissions(db, current_user.role)
    return AdminMeResponse(
        id=current_user.id,
        email=current_user.email,
        display_name=current_user.display_name,
        role=_role_name(current_user),
        is_active=current_user.is_active,
        permissions=sorted(p.value for p in permissions),
        mfa_enabled=bool(getattr(current_user, "mfa_enabled", False)),
    )
