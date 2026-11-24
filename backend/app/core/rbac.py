"""Minimal role/permission matrix shared by API guards.

P0 only exposes merchant-owner permissions. Admin/Support roles are declared now
so the identity model is stable, but their platform endpoints arrive in P1.
"""

from __future__ import annotations

import enum

from app.models.enums import UserRole


class Permission(str, enum.Enum):
    FINANCE_READ = "finance:read"
    FINANCE_WRITE = "finance:write"
    RECONCILIATION_READ = "reconciliation:read"
    RECONCILIATION_WRITE = "reconciliation:write"
    AUDIT_READ = "audit:read"
    AI_ANALYSIS_READ = "ai_analysis:read"
    AI_ANALYSIS_WRITE = "ai_analysis:write"
    SUPPORT_CONTEXT_READ = "support:context:read"
    SUPPORT_FINANCE_ACCESS = "support:finance:access"


ROLE_PERMISSIONS: dict[UserRole, frozenset[Permission]] = {
    UserRole.MERCHANT_OWNER: frozenset(
        {
            Permission.FINANCE_READ,
            Permission.FINANCE_WRITE,
            Permission.RECONCILIATION_READ,
            Permission.RECONCILIATION_WRITE,
            Permission.AUDIT_READ,
            Permission.AI_ANALYSIS_READ,
            Permission.AI_ANALYSIS_WRITE,
        }
    ),
    # P1 roles: no merchant-finance permission by default. Support must request
    # an explicit, audited exception before reading financial data.
    UserRole.ADMIN: frozenset(),
    UserRole.SUPPORT: frozenset({Permission.SUPPORT_CONTEXT_READ}),
}


def has_permission(role: UserRole | str | None, permission: Permission) -> bool:
    if role is None:
        return False
    try:
        normalized = role if isinstance(role, UserRole) else UserRole(role)
    except ValueError:
        return False
    return permission in ROLE_PERMISSIONS.get(normalized, frozenset())
