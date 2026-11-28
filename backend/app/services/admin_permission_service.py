from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rbac import (
    ADMIN_PERMISSIONS,
    ROLE_PERMISSIONS,
    Permission,
    is_admin_permission,
    is_delegable_admin_permission,
)
from app.models.admin import RolePermissionOverride
from app.models.enums import UserRole
from app.models.merchant import User
from app.services.audit_service import record_audit


def normalize_role(role: UserRole | str | None) -> UserRole | None:
    if role is None:
        return None
    if isinstance(role, UserRole):
        return role
    try:
        return UserRole(role)
    except ValueError:
        return None


def effective_permissions(db: Session, role: UserRole | str | None) -> frozenset[Permission]:
    normalized = normalize_role(role)
    if normalized is None or normalized == UserRole.MERCHANT_OWNER:
        return frozenset()
    # Le SUPER_ADMIN ne peut jamais être Privé de ses permissions par une ligne
    # de la table d'overrides : cela garantit une voie de récupération.
    if normalized == UserRole.SUPER_ADMIN:
        return ADMIN_PERMISSIONS

    base = set(ROLE_PERMISSIONS.get(normalized, frozenset()))
    rows = db.execute(
        select(RolePermissionOverride).where(RolePermissionOverride.role == normalized.value)
    ).scalars().all()
    for row in rows:
        try:
            permission = Permission(row.permission)
        except ValueError:
            continue
        if not is_delegable_admin_permission(permission):
            # Défense en profondeur : une ligne insérée directement en base ne
            # peut pas accorder une permission non délégable.
            continue
        if row.enabled:
            base.add(permission)
        else:
            base.discard(permission)
    return frozenset(base)


def has_admin_permission(db: Session, user: User, permission: Permission) -> bool:
    if not is_admin_permission(permission):
        return False
    if not user.is_active:
        return False
    role = normalize_role(user.role)
    if role is None or role == UserRole.MERCHANT_OWNER:
        return False
    return permission in effective_permissions(db, role)


def set_role_permission(
    db: Session,
    *,
    role: UserRole | str,
    permission: Permission,
    enabled: bool,
    actor: User,
) -> RolePermissionOverride:
    normalized = normalize_role(role)
    if normalized is None or normalized in {UserRole.MERCHANT_OWNER, UserRole.SUPER_ADMIN}:
        raise ValueError("Role cannot be overridden")
    if not is_admin_permission(permission):
        raise ValueError("Only admin permissions can be overridden")
    if not is_delegable_admin_permission(permission):
        raise ValueError("This permission cannot be delegated")

    row = db.execute(
        select(RolePermissionOverride).where(
            RolePermissionOverride.role == normalized.value,
            RolePermissionOverride.permission == permission.value,
        )
    ).scalar_one_or_none()
    if row is None:
        row = RolePermissionOverride(
            role=normalized.value,
            permission=permission.value,
            enabled=enabled,
            updated_by_user_id=actor.id,
        )
        db.add(row)
    else:
        row.enabled = enabled
        row.updated_by_user_id = actor.id
    db.flush()

    record_audit(
        db,
        action="admin.role.permission_changed",
        resource_type="role_permission",
        resource_id=f"{normalized.value}:{permission.value}",
        actor=actor,
        metadata={"permission": permission.value, "enabled": enabled},
    )
    return row


def revoke_admin_sessions(db: Session, *, user: User, actor: User) -> User:
    user.admin_token_version += 1
    db.flush()
    record_audit(
        db,
        action="admin.session.revoked",
        resource_type="user",
        resource_id=user.id,
        business_id=None,
        actor=actor,
        metadata={"target_role": user.role.value if isinstance(user.role, UserRole) else str(user.role)},
    )
    return user


def count_active_super_admins(db: Session, *, excluding_user_id: str | None = None) -> int:
    stmt = select(User).where(
        User.role == UserRole.SUPER_ADMIN,
        User.is_active.is_(True),
    )
    if excluding_user_id:
        stmt = stmt.where(User.id != excluding_user_id)
    return len(db.execute(stmt).scalars().all())
