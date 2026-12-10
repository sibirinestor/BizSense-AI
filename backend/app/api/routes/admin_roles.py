from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.rbac import (
    ADMIN_PERMISSIONS,
    NON_DELEGABLE_PERMISSIONS,
    Permission,
    is_admin_permission,
    is_delegable_admin_permission,
)
from app.core.security import hash_password
from app.models.admin import RolePermissionOverride
from app.models.enums import UserRole
from app.models.merchant import User
from app.services.admin_permission_service import (
    count_active_super_admins,
    effective_permissions,
    lock_super_admin_guard,
    normalize_role,
    revoke_admin_sessions,
    set_role_permission,
)
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin/roles", tags=["admin-roles"])


def _clean_reason(reason: str | None) -> str | None:
    """Justification optionnelle transmise par l'UI (Lot G) : nettoyée et bornée.

    Le backend reste l'autorité : le frontend ne peut pas forcer une valeur
    arbitrairement longue, et un motif vide est normalisé en `None`. L'audit
    perdure même sans motif (l'acte sensible reste journalisé).
    """
    if not reason:
        return None
    cleaned = reason.strip()[:500]
    return cleaned or None


def _deny(
    db: Session,
    *,
    admin: User,
    request: Request,
    action: str,
    resource_type: str,
    resource_id: str | None,
    reason: str,
    detail: str,
) -> None:
    """Journalise un refus de sécurité sans exposer de donnée sensible."""
    record_audit(
        db,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        actor=admin,
        request=request,
        status="denied",
        metadata={"reason": reason},
    )
    db.commit()
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


class CreateAdminRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=255)
    display_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=12, max_length=255)
    role: str = Field(..., pattern="^(admin|support|super_admin)$")
    reason: str | None = Field(default=None, max_length=500)


class UpdateAdminRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str | None = Field(default=None, pattern="^(admin|support|super_admin)$")
    is_active: bool | None = None
    reason: str | None = Field(default=None, max_length=500)


class PermissionOverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str = Field(..., pattern="^(admin|support|super_admin)$")
    permission: str = Field(..., min_length=3, max_length=64)
    enabled: bool
    reason: str | None = Field(default=None, max_length=500)


@router.get("")
def list_roles(
    _admin=Depends(require_admin_permission(Permission.ADMIN_ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    result = []
    for role in (UserRole.SUPER_ADMIN, UserRole.ADMIN, UserRole.SUPPORT):
        permissions = effective_permissions(db, role)
        result.append(
            {
                "role": role.value,
                "permissions": sorted(permission.value for permission in permissions),
            }
        )
    return {
        "roles": result,
        "delegable_admin_permissions": sorted(
            p.value for p in ADMIN_PERMISSIONS if p not in NON_DELEGABLE_PERMISSIONS
        ),
        "non_delegable_admin_permissions": sorted(p.value for p in NON_DELEGABLE_PERMISSIONS),
    }


@router.get("/admins")
def list_admins(
    _admin=Depends(require_admin_permission(Permission.ADMIN_ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    users = db.execute(
        select(User).where(User.role.in_([UserRole.ADMIN, UserRole.SUPPORT, UserRole.SUPER_ADMIN]))
    ).scalars().all()
    return {
        "items": [
            {
                "id": user.id,
                "email": user.email,
                "display_name": user.display_name,
                "role": user.role.value if isinstance(user.role, UserRole) else str(user.role),
                "is_active": user.is_active,
                "is_verified": user.is_verified,
                "admin_token_version": user.admin_token_version,
            }
            for user in users
        ]
    }


@router.post("/admins", status_code=status.HTTP_201_CREATED)
def create_admin(
    payload: CreateAdminRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    email = payload.email.strip().lower()
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already in use")
    role = UserRole(payload.role)
    if role == UserRole.SUPER_ADMIN:
        _deny(
            db,
            admin=admin,
            request=request,
            action="admin.role.super_admin_creation_denied",
            resource_type="user",
            resource_id=None,
            reason="super_admin_creation_via_api",
            detail="SUPER_ADMIN can only be created by the server bootstrap CLI",
        )
    user = User(
        email=email,
        display_name=payload.display_name.strip(),
        hashed_password=hash_password(payload.password),
        role=role,
        is_active=True,
        is_verified=True,
        admin_token_version=0,
    )
    db.add(user)
    db.flush()
    record_audit(
        db,
        action="admin.role.admin_created",
        resource_type="user",
        resource_id=user.id,
        actor=admin,
        request=request,
        metadata={"role": role.value, "reason": _clean_reason(payload.reason)},
    )
    db.commit()
    return {
        "id": user.id,
        "email": user.email,
        "role": role.value,
        "is_active": True,
    }


@router.patch("/admins/{user_id}")
def update_admin(
    user_id: str,
    payload: UpdateAdminRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None or user.role == UserRole.MERCHANT_OWNER:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Administrator not found")
    if payload.role is not None:
        new_role = UserRole(payload.role)
        if new_role == UserRole.SUPER_ADMIN:
            _deny(
                db,
                admin=admin,
                request=request,
                action="admin.role.super_admin_promotion_denied",
                resource_type="user",
                resource_id=user.id,
                reason="super_admin_promotion_via_api",
                detail="SUPER_ADMIN promotion is not available through the API",
            )
        if user.id == admin.id:
            _deny(
                db,
                admin=admin,
                request=request,
                action="admin.role.self_change_denied",
                resource_type="user",
                resource_id=user.id,
                reason="self_role_change",
                detail="An administrator cannot change their own role",
            )
    if user.id == admin.id and payload.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot deactivate the current administrator",
        )

    changes: dict[str, object] = {}
    if payload.role is not None:
        new_role = UserRole(payload.role)
        leaving_super = user.role == UserRole.SUPER_ADMIN and new_role != UserRole.SUPER_ADMIN
        if leaving_super:
            lock_super_admin_guard(db)
        if leaving_super and count_active_super_admins(db, excluding_user_id=user.id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The last active SUPER_ADMIN cannot lose that role",
            )
        changes["role"] = new_role.value
        user.role = new_role
    if payload.is_active is not None:
        if user.role == UserRole.SUPER_ADMIN and not payload.is_active:
            lock_super_admin_guard(db)
        if (
            user.role == UserRole.SUPER_ADMIN
            and not payload.is_active
            and count_active_super_admins(db, excluding_user_id=user.id) == 0
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The last active SUPER_ADMIN cannot be disabled",
            )
        changes["is_active"] = payload.is_active
        user.is_active = payload.is_active

    if not changes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No field to update")
    user.admin_token_version += 1
    record_audit(
        db,
        action="admin.role.admin_updated",
        resource_type="user",
        resource_id=user.id,
        actor=admin,
        request=request,
        metadata={"changes": changes, "reason": _clean_reason(payload.reason)},
    )
    db.commit()
    return {
        "id": user.id,
        "role": user.role.value if isinstance(user.role, UserRole) else str(user.role),
        "is_active": user.is_active,
        "admin_token_version": user.admin_token_version,
    }


@router.post("/admins/{user_id}/revoke-sessions")
def revoke_admin_sessions_route(
    user_id: str,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None or user.role == UserRole.MERCHANT_OWNER:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Administrator not found")
    revoke_admin_sessions(db, user=user, actor=admin)
    db.commit()
    return {"ok": True, "admin_token_version": user.admin_token_version}


@router.put("/permissions")
def set_permission_override(
    payload: PermissionOverrideRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    role = normalize_role(payload.role)
    try:
        permission = Permission(payload.permission)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown permission")
    if not is_admin_permission(permission):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only admin permissions can be overridden",
        )
    if not is_delegable_admin_permission(permission):
        _deny(
            db,
            admin=admin,
            request=request,
            action="admin.role.permission_delegation_denied",
            resource_type="role_permission",
            resource_id=f"{payload.role}:{permission.value}",
            reason="non_delegable_permission",
            detail="This permission cannot be delegated",
        )
    cleaned_reason = _clean_reason(payload.reason)  # validation du champ (borne) avant écriture
    try:
        row = set_role_permission(
            db,
            role=role,
            permission=permission,
            enabled=payload.enabled,
            actor=admin,
            reason=cleaned_reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    db.commit()
    return {
        "role": row.role,
        "permission": row.permission,
        "enabled": row.enabled,
    }


@router.post("/admins/{user_id}/mfa/reset")
def reset_admin_mfa(
    user_id: str,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    """Réinitialisation MFA par un autre administrateur habilité (perte du second facteur)."""
    if user_id == admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Un administrateur ne peut pas réinitialiser sa propre MFA.")
    target = db.get(User, user_id)
    if target is None or target.role == UserRole.MERCHANT_OWNER:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Administrateur introuvable")
    target.mfa_enabled = False
    target.mfa_secret = None
    target.mfa_recovery_codes_json = None
    revoke_admin_sessions(db, user=target, actor=admin)
    record_audit(
        db,
        action="admin.mfa.reset",
        resource_type="user",
        resource_id=target.id,
        actor=admin,
        request=request,
        status="success",
        metadata={"target_role": target.role.value if isinstance(target.role, UserRole) else str(target.role)},
    )
    db.commit()
    return {"id": target.id, "mfa_enabled": False}


@router.get("/permissions")
def list_permission_overrides(
    _admin=Depends(require_admin_permission(Permission.ADMIN_ROLE_MANAGE)),
    db: Session = Depends(get_db),
):
    rows = db.execute(select(RolePermissionOverride)).scalars().all()
    return {
        "items": [
            {
                "role": row.role,
                "permission": row.permission,
                "enabled": row.enabled,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }
            for row in rows
        ]
    }
