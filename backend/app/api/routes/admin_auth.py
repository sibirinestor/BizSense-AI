from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin_user, get_db
from app.core.config import get_settings
from app.core.rbac import Permission
from app.core.rate_limit import LoginRateLimiter
from app.core.security import create_admin_access_token, verify_password
from app.models.enums import UserRole
from app.models.merchant import User
from app.services.admin_permission_service import (
    effective_permissions,
    revoke_admin_sessions,
)
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin/auth", tags=["admin-auth"])

_settings = get_settings()
admin_login_limiter = LoginRateLimiter(
    max_attempts=_settings.auth_login_max_attempts,
    window_seconds=_settings.auth_login_window_seconds,
)


class AdminLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)


class AdminTokenResponse(BaseModel):
    access_token: str
    token_type: str = "admin_access"
    expires_in: int
    role: str


class AdminMeResponse(BaseModel):
    id: str
    email: str | None
    display_name: str | None
    role: str
    is_active: bool
    permissions: list[str]


@router.post("/login", response_model=AdminTokenResponse)
def admin_login(payload: AdminLoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    client_host = getattr(getattr(request, "client", None), "host", None) or "unknown"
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

    role = user.role.value if isinstance(user.role, UserRole) else str(user.role)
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

    token, expires_in = create_admin_access_token(
        subject=user.id,
        version=user.admin_token_version,
        hashed_password=user.hashed_password,
    )
    admin_login_limiter.reset(limiter_key)
    record_audit(
        db,
        action="admin.login",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        request=request,
    )
    db.commit()
    return AdminTokenResponse(
        access_token=token,
        expires_in=expires_in,
        role=role,
    )


@router.post("/logout")
def admin_logout(
    request: Request,
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    revoke_admin_sessions(db, user=current_user, actor=current_user)
    db.commit()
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
        role=current_user.role.value
        if isinstance(current_user.role, UserRole)
        else str(current_user.role),
        is_active=current_user.is_active,
        permissions=sorted(p.value for p in permissions),
    )
