"""Role/permission matrix shared by merchant and platform API guards.

Merchant permissions remain unchanged. Platform (admin) permissions are kept in
a separate whitelist: a role-permission override can never grant a finance or
merchant-tenant permission to an administrative role.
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
    # Commerce team administration (Lot B). Roles internes au commerce, jamais
    # accordés aux rôles plateforme admin:* et réciproquement.
    BUSINESS_MEMBER_READ = "business:member:read"
    BUSINESS_MEMBER_WRITE = "business:member:write"

    # Platform administration. Never grant these to MERCHANT_OWNER.
    ADMIN_DASHBOARD_READ = "admin:dashboard:read"
    ADMIN_USER_READ = "admin:user:read"
    ADMIN_USER_WRITE = "admin:user:write"
    ADMIN_BUSINESS_READ = "admin:business:read"
    ADMIN_TRANSACTION_READ = "admin:transaction:read"
    ADMIN_WHATSAPP_READ = "admin:whatsapp:read"
    ADMIN_CONVERSATION_READ = "admin:conversation:read"
    ADMIN_INTEGRATION_READ = "admin:integration:read"
    ADMIN_AUDIT_READ = "admin:audit:read"
    ADMIN_ROLE_MANAGE = "admin:role:manage"
    ADMIN_SETTINGS_READ = "admin:settings:read"
    ADMIN_SETTINGS_WRITE = "admin:settings:write"
    ADMIN_PII_PHONE_READ = "admin:pii:phone:read"
    ADMIN_SUBSCRIPTION_READ = "admin:subscription:read"
    ADMIN_SUBSCRIPTION_WRITE = "admin:subscription:write"
    ADMIN_BILLING_READ = "admin:billing:read"
    ADMIN_CONTENT_WRITE = "admin:content:write"
    ADMIN_REPORT_READ = "admin:report:read"
    ADMIN_SUPPORT_MANAGE = "admin:support:manage"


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
    # Platform roles: no merchant-finance permission by default. Support must
    # request an explicit, audited exception before reading financial data.
    UserRole.ADMIN: frozenset(
        {
            Permission.ADMIN_DASHBOARD_READ,
            Permission.ADMIN_USER_READ,
            Permission.ADMIN_USER_WRITE,
            Permission.ADMIN_BUSINESS_READ,
            Permission.ADMIN_TRANSACTION_READ,
            Permission.ADMIN_WHATSAPP_READ,
            Permission.ADMIN_INTEGRATION_READ,
            Permission.ADMIN_AUDIT_READ,
            Permission.ADMIN_SUBSCRIPTION_READ,
            Permission.ADMIN_BILLING_READ,
            Permission.ADMIN_REPORT_READ,
        }
    ),
    UserRole.SUPPORT: frozenset(
        {
            Permission.SUPPORT_CONTEXT_READ,
            Permission.ADMIN_DASHBOARD_READ,
            Permission.ADMIN_USER_READ,
            Permission.ADMIN_BUSINESS_READ,
            Permission.ADMIN_WHATSAPP_READ,
            Permission.ADMIN_INTEGRATION_READ,
            Permission.ADMIN_SUPPORT_MANAGE,
        }
    ),
    UserRole.SUPER_ADMIN: frozenset(),  # populated from ADMIN_PERMISSIONS below
}


ADMIN_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.ADMIN_DASHBOARD_READ,
        Permission.ADMIN_USER_READ,
        Permission.ADMIN_USER_WRITE,
        Permission.ADMIN_BUSINESS_READ,
        Permission.ADMIN_TRANSACTION_READ,
        Permission.ADMIN_WHATSAPP_READ,
        Permission.ADMIN_CONVERSATION_READ,
        Permission.ADMIN_INTEGRATION_READ,
        Permission.ADMIN_AUDIT_READ,
        Permission.ADMIN_ROLE_MANAGE,
        Permission.ADMIN_SETTINGS_READ,
        Permission.ADMIN_SETTINGS_WRITE,
        Permission.ADMIN_PII_PHONE_READ,
        Permission.ADMIN_SUBSCRIPTION_READ,
        Permission.ADMIN_SUBSCRIPTION_WRITE,
        Permission.ADMIN_BILLING_READ,
        Permission.ADMIN_CONTENT_WRITE,
        Permission.ADMIN_REPORT_READ,
        Permission.ADMIN_SUPPORT_MANAGE,
    }
)

ROLE_PERMISSIONS[UserRole.SUPER_ADMIN] = ADMIN_PERMISSIONS

# Ces permissions ne peuvent jamais être déléguées par le mécanisme d'overrides.
# Elles sont vérifiées côté backend, indépendamment de toute interface.
NON_DELEGABLE_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.ADMIN_ROLE_MANAGE,
        Permission.ADMIN_SETTINGS_WRITE,
        Permission.ADMIN_PII_PHONE_READ,
        Permission.ADMIN_CONVERSATION_READ,
        Permission.ADMIN_SUBSCRIPTION_WRITE,
        Permission.ADMIN_CONTENT_WRITE,
    }
)


def is_admin_permission(permission: Permission) -> bool:
    return permission in ADMIN_PERMISSIONS


def is_delegable_admin_permission(permission: Permission) -> bool:
    """True uniquement pour une permission admin pouvant être surchargée."""
    return is_admin_permission(permission) and permission not in NON_DELEGABLE_PERMISSIONS


def has_permission(role: UserRole | str | None, permission: Permission) -> bool:
    if role is None:
        return False
    try:
        normalized = role if isinstance(role, UserRole) else UserRole(role)
    except ValueError:
        return False
    return permission in ROLE_PERMISSIONS.get(normalized, frozenset())
