"""Gestion d’équipe d’un commerce (Lot B) — adhésions, invitations, garde-fous.

Règles centrales, toutes vérifiées côté serveur :
- le rôle vit sur l’adhésion (`BusinessMembership`), jamais sur `User.role` ;
- le fondateur (`Business.owner_user_id`) est implicitement `owner` actif ;
- le **dernier propriétaire actif ne peut jamais** être rétrogradé,
  suspendu ni révoqué (409 explicite, comptage en transaction) ;
- un utilisateur ne peut ni se suspendre/révoquer lui-même ni se rétrograder ;
- invitations : jeton à usage unique, seule son empreinte SHA-256 est
  stockée, expiration 7 jours, acceptation uniquement par un utilisateur
  authentifié dont l’e-mail correspond à l’invitation ;
- suspension / révocation d’un membre : sessions marchandes révoquées via
  l’incrément de `auth_token_version` (même mécanisme que l’auth existante) ;
- chaque action sensible est journalisée via `record_audit`, y compris les refus.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.rbac import Permission
from app.core.time_utils import as_utc
from app.models.enums import UserRole
from app.models.membership import (
    BusinessInvitation,
    BusinessMembership,
    BusinessRole,
    InvitationStatus,
    MembershipStatus,
)
from app.models.merchant import Business, User
from app.services.audit_service import record_audit

INVITATION_TTL_DAYS = 7
ASSIGNABLE_ROLES = {
    BusinessRole.ADMIN.value,
    BusinessRole.MANAGER.value,
    BusinessRole.COLLABORATOR.value,
    BusinessRole.VIEWER.value,
}

# Permissions internes par rôle d’adhésion. Aucune permission `admin:*`.
ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    BusinessRole.OWNER.value: frozenset({
        Permission.FINANCE_READ, Permission.FINANCE_WRITE,
        Permission.RECONCILIATION_READ, Permission.RECONCILIATION_WRITE,
        Permission.AUDIT_READ, Permission.AI_ANALYSIS_READ, Permission.AI_ANALYSIS_WRITE,
        Permission.BUSINESS_MEMBER_READ, Permission.BUSINESS_MEMBER_WRITE,
    }),
    BusinessRole.ADMIN.value: frozenset({
        Permission.FINANCE_READ, Permission.FINANCE_WRITE,
        Permission.RECONCILIATION_READ, Permission.RECONCILIATION_WRITE,
        Permission.AUDIT_READ, Permission.AI_ANALYSIS_READ, Permission.AI_ANALYSIS_WRITE,
        Permission.BUSINESS_MEMBER_READ, Permission.BUSINESS_MEMBER_WRITE,
    }),
    BusinessRole.MANAGER.value: frozenset({
        Permission.FINANCE_READ, Permission.FINANCE_WRITE,
        Permission.RECONCILIATION_READ, Permission.RECONCILIATION_WRITE,
        Permission.AI_ANALYSIS_READ, Permission.AI_ANALYSIS_WRITE,
        Permission.BUSINESS_MEMBER_READ,
    }),
    BusinessRole.COLLABORATOR.value: frozenset({
        Permission.FINANCE_READ, Permission.FINANCE_WRITE,
        Permission.AI_ANALYSIS_READ, Permission.AI_ANALYSIS_WRITE,
        Permission.BUSINESS_MEMBER_READ,
    }),
    BusinessRole.VIEWER.value: frozenset({
        Permission.FINANCE_READ, Permission.RECONCILIATION_READ,
        Permission.AUDIT_READ, Permission.AI_ANALYSIS_READ,
        Permission.BUSINESS_MEMBER_READ,
    }),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_email(value: str | None) -> str:
    return (value or "").strip().lower()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _error(db: Session, *, actor: User, request: Request | None, action: str, business_id: str,
           reason: str, detail: str, code: int = status.HTTP_409_CONFLICT,
           resource_id: str | None = None) -> None:
    try:
        record_audit(db, action=action, resource_type="business_membership",
                     resource_id=resource_id, business_id=business_id, actor=actor,
                     request=request, status="denied", metadata={"reason": reason})
        db.flush()
    except Exception:
        db.rollback()
    raise HTTPException(status_code=code, detail=detail)


def ensure_founder_membership(db: Session, business: Business) -> BusinessMembership:
    """Garantit la ligne d’adhésion du fondateur (owner actif)."""
    row = db.execute(
        select(BusinessMembership).where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.user_id == business.owner_user_id,
        )
    ).scalar_one_or_none()
    if row is None:
        row = BusinessMembership(
            business_id=business.id, user_id=business.owner_user_id,
            role=BusinessRole.OWNER.value, status=MembershipStatus.ACTIVE.value,
        )
        db.add(row)
        db.flush()
    return row


def get_membership(db: Session, *, business_id: str, user_id: str) -> BusinessMembership | None:
    return db.execute(
        select(BusinessMembership).where(
            BusinessMembership.business_id == business_id,
            BusinessMembership.user_id == user_id,
        )
    ).scalar_one_or_none()


def effective_role(db: Session, *, business: Business, user: User) -> str | None:
    """Rôle effectif : fondateur = owner implicite ; sinon adhésion active."""
    if business.owner_user_id == user.id:
        return BusinessRole.OWNER.value
    row = get_membership(db, business_id=business.id, user_id=user.id)
    if row is None or row.status != MembershipStatus.ACTIVE.value:
        return None
    return row.role


def membership_permissions(db: Session, *, business: Business, user: User) -> frozenset[Permission]:
    role = effective_role(db, business=business, user=user)
    if role is None:
        return frozenset()
    return ROLE_PERMISSIONS.get(role, frozenset())


def has_membership_permission(db: Session, *, business: Business, user: User, permission: Permission) -> bool:
    return permission in membership_permissions(db, business=business, user=user)


def active_owner_count(db: Session, business: Business) -> int:
    ensure_founder_membership(db, business)
    return int(db.execute(
        select(func.count()).select_from(BusinessMembership).where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.role == BusinessRole.OWNER.value,
            BusinessMembership.status == MembershipStatus.ACTIVE.value,
        )
    ).scalar_one())


def _target_membership(db: Session, business: Business, target_user_id: str) -> BusinessMembership:
    ensure_founder_membership(db, business)
    row = get_membership(db, business_id=business.id, user_id=target_user_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
    return row


def _guard_last_owner(db: Session, *, business: Business, membership: BusinessMembership,
                        actor: User, request: Request | None, action: str) -> None:
    if membership.role == BusinessRole.OWNER.value and membership.status == MembershipStatus.ACTIVE.value:
        if active_owner_count(db, business) <= 1:
            _error(db, actor=actor, request=request, action=action, business_id=business.id,
                   reason="last_owner_protected", resource_id=membership.user_id,
                   detail="Le dernier propriétaire actif du commerce ne peut pas être modifié ou désactivé.")


def _guard_self(actor: User, target_user_id: str, db: Session, *, business_id: str,
                request: Request | None, action: str) -> None:
    if actor.id == target_user_id:
        _error(db, actor=actor, request=request, action=action, business_id=business_id,
               reason="self_action_forbidden", resource_id=target_user_id,
               detail="Vous ne pouvez pas effectuer cette action sur votre propre accès.")


def _revoke_member_sessions(user: User) -> None:
    user.auth_token_version = int(user.auth_token_version or 0) + 1


def list_members(db: Session, business: Business, *, search: str | None = None,
                 page: int = 1, page_size: int = 25) -> dict:
    ensure_founder_membership(db, business)
    stmt = select(BusinessMembership).where(BusinessMembership.business_id == business.id)
    if search and search.strip():
        needle = _normalize_email(search)
        user_ids = db.execute(
            select(User.id).where(
                User.email.is_not(None),
                func.lower(User.email).contains(needle),
            )
        ).scalars().all()
        stmt = stmt.where(BusinessMembership.user_id.in_(user_ids))
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(BusinessMembership.created_at.asc())
        .offset((max(page, 1) - 1) * max(page_size, 1))
        .limit(max(page_size, 1))
    ).scalars().all()
    items = []
    for row in rows:
        user = db.get(User, row.user_id)
        items.append({
            "membership_id": row.id, "user_id": row.user_id, "role": row.role,
            "status": row.status,
            "display_name": user.display_name if user else None,
            "email": user.email if user else None,
            "is_founder": row.user_id == business.owner_user_id,
            "is_self": user is not None and False,  # rempli par la route
            "created_at": row.created_at.isoformat() if row.created_at else None,
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def serialize_member(db: Session, business: Business, membership: BusinessMembership, actor: User) -> dict:
    user = db.get(User, membership.user_id)
    return {
        "membership_id": membership.id, "user_id": membership.user_id, "role": membership.role,
        "status": membership.status,
        "display_name": user.display_name if user else None,
        "email": user.email if user else None,
        "is_founder": membership.user_id == business.owner_user_id,
        "is_self": membership.user_id == actor.id,
        "created_at": membership.created_at.isoformat() if membership.created_at else None,
    }


def change_role(db: Session, *, business: Business, actor: User, target_user_id: str,
                new_role: str, request: Request | None = None, reason: str | None = None) -> BusinessMembership:
    if new_role not in ASSIGNABLE_ROLES and new_role != BusinessRole.OWNER.value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role")
    membership = _target_membership(db, business, target_user_id)
    _guard_self(actor, target_user_id, db, business_id=business.id, request=request,
                action="business.member.role_denied")
    _guard_last_owner(db, business=business, membership=membership, actor=actor,
                      request=request, action="business.member.role_denied")
    previous = membership.role
    membership.role = new_role
    if membership.status != MembershipStatus.ACTIVE.value:
        membership.status = MembershipStatus.ACTIVE.value
        membership.suspended_reason = None
    record_audit(db, action="business.member.role_changed", resource_type="business_membership",
                 resource_id=membership.id, business_id=business.id, actor=actor, request=request,
                 metadata={"target_user_id": target_user_id, "previous_role": previous,
                           "new_role": new_role, **({"reason": reason} if reason else {})})
    db.flush()
    return membership


def suspend_member(db: Session, *, business: Business, actor: User, target_user_id: str,
                   reason: str | None = None, request: Request | None = None) -> BusinessMembership:
    membership = _target_membership(db, business, target_user_id)
    _guard_self(actor, target_user_id, db, business_id=business.id, request=request,
                action="business.member.suspend_denied")
    _guard_last_owner(db, business=business, membership=membership, actor=actor,
                      request=request, action="business.member.suspend_denied")
    membership.status = MembershipStatus.SUSPENDED.value
    membership.suspended_reason = (reason or "")[:500] or None
    target = db.get(User, target_user_id)
    if target is not None:
        _revoke_member_sessions(target)
    record_audit(db, action="business.member.suspended", resource_type="business_membership",
                 resource_id=membership.id, business_id=business.id, actor=actor, request=request,
                 metadata={"target_user_id": target_user_id, **({"reason": reason} if reason else {})})
    db.flush()
    return membership


def reactivate_member(db: Session, *, business: Business, actor: User, target_user_id: str,
                      request: Request | None = None) -> BusinessMembership:
    membership = _target_membership(db, business, target_user_id)
    membership.status = MembershipStatus.ACTIVE.value
    membership.suspended_reason = None
    record_audit(db, action="business.member.reactivated", resource_type="business_membership",
                 resource_id=membership.id, business_id=business.id, actor=actor, request=request,
                 metadata={"target_user_id": target_user_id})
    db.flush()
    return membership


def revoke_member(db: Session, *, business: Business, actor: User, target_user_id: str,
                  reason: str | None = None, request: Request | None = None) -> BusinessMembership:
    membership = _target_membership(db, business, target_user_id)
    _guard_self(actor, target_user_id, db, business_id=business.id, request=request,
                action="business.member.revoke_denied")
    _guard_last_owner(db, business=business, membership=membership, actor=actor,
                      request=request, action="business.member.revoke_denied")
    membership.status = MembershipStatus.REVOKED.value
    target = db.get(User, target_user_id)
    if target is not None:
        _revoke_member_sessions(target)
    record_audit(db, action="business.member.revoked", resource_type="business_membership",
                 resource_id=membership.id, business_id=business.id, actor=actor, request=request,
                 metadata={"target_user_id": target_user_id, **({"reason": reason} if reason else {})})
    db.flush()
    return membership


def revoke_member_sessions_only(db: Session, *, business: Business, actor: User, target_user_id: str,
                                request: Request | None = None) -> None:
    membership = _target_membership(db, business, target_user_id)
    target = db.get(User, target_user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
    _revoke_member_sessions(target)
    record_audit(db, action="business.member.sessions_revoked", resource_type="business_membership",
                 resource_id=membership.id, business_id=business.id, actor=actor, request=request,
                 metadata={"target_user_id": target_user_id})
    db.flush()


def create_invitation(db: Session, *, business: Business, actor: User, email: str, role: str,
                      request: Request | None = None) -> tuple[BusinessInvitation, str]:
    normalized = _normalize_email(email)
    if "@" not in normalized or len(normalized) < 3:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Valid email required")
    if role not in ASSIGNABLE_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role")
    ensure_founder_membership(db, business)
    existing_user = db.execute(select(User).where(func.lower(User.email) == normalized)).scalar_one_or_none()
    if existing_user is not None:
        member = get_membership(db, business_id=business.id, user_id=existing_user.id)
        if member is not None and member.status == MembershipStatus.ACTIVE.value:
            _error(db, actor=actor, request=request, action="business.invitation.denied",
                   business_id=business.id, reason="already_member", resource_id=existing_user.id,
                   detail="Cet utilisateur est déjà membre actif du commerce.")
    now = _utcnow()
    pending = db.execute(
        select(BusinessInvitation).where(
            BusinessInvitation.business_id == business.id,
            BusinessInvitation.email_normalized == normalized,
            BusinessInvitation.status == InvitationStatus.PENDING.value,
        )
    ).scalars().all()
    for inv in pending:
        if as_utc(inv.expires_at) > now:
            _error(db, actor=actor, request=request, action="business.invitation.denied",
                   business_id=business.id, reason="invitation_pending", resource_id=inv.id,
                   detail="Une invitation est déjà en attente pour cet e-mail.")
        inv.status = InvitationStatus.EXPIRED.value
    token = secrets.token_urlsafe(32)
    invitation = BusinessInvitation(
        business_id=business.id, email_normalized=normalized, role=role,
        token_hash=_hash_token(token), status=InvitationStatus.PENDING.value,
        invited_by_user_id=actor.id, expires_at=now + timedelta(days=INVITATION_TTL_DAYS),
    )
    db.add(invitation)
    db.flush()
    record_audit(db, action="business.invitation.created", resource_type="business_invitation",
                 resource_id=invitation.id, business_id=business.id, actor=actor, request=request,
                 metadata={"email": normalized, "role": role, "expires_days": INVITATION_TTL_DAYS})
    db.flush()
    return invitation, token


def list_invitations(db: Session, business: Business) -> list[BusinessInvitation]:
    rows = db.execute(
        select(BusinessInvitation).where(BusinessInvitation.business_id == business.id)
        .order_by(BusinessInvitation.created_at.desc())
    ).scalars().all()
    now = _utcnow()
    for inv in rows:
        if inv.status == InvitationStatus.PENDING.value and as_utc(inv.expires_at) <= now:
            inv.status = InvitationStatus.EXPIRED.value
    db.flush()
    return rows


def _invitation_by_token(db: Session, token: str) -> BusinessInvitation:
    invitation = db.execute(
        select(BusinessInvitation).where(BusinessInvitation.token_hash == _hash_token(token))
    ).scalar_one_or_none()
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")
    return invitation


def accept_invitation(db: Session, *, token: str, user: User, request: Request | None = None) -> BusinessMembership:
    invitation = _invitation_by_token(db, token)
    business = db.get(Business, invitation.business_id)
    if business is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")
    user_email = _normalize_email(user.email)
    if not user_email or user_email != invitation.email_normalized:
        _error(db, actor=user, request=request, action="business.invitation.accept_denied",
               business_id=business.id, reason="email_mismatch", resource_id=invitation.id,
               code=status.HTTP_403_FORBIDDEN,
               detail="Cette invitation est adressée à une autre adresse e-mail.")
    now = _utcnow()
    if invitation.status == InvitationStatus.PENDING.value and as_utc(invitation.expires_at) <= now:
        invitation.status = InvitationStatus.EXPIRED.value
        db.flush()
        _error(db, actor=user, request=request, action="business.invitation.accept_denied",
               business_id=business.id, reason="expired", resource_id=invitation.id,
               detail="Cette invitation a expiré.")
    if invitation.status != InvitationStatus.PENDING.value:
        _error(db, actor=user, request=request, action="business.invitation.accept_denied",
               business_id=business.id, reason=f"status_{invitation.status}", resource_id=invitation.id,
               detail="Cette invitation ne peut plus être acceptée.")
    ensure_founder_membership(db, business)
    membership = get_membership(db, business_id=business.id, user_id=user.id)
    if membership is None:
        membership = BusinessMembership(
            business_id=business.id, user_id=user.id, role=invitation.role,
            status=MembershipStatus.ACTIVE.value, invited_by_user_id=invitation.invited_by_user_id,
        )
        db.add(membership)
    else:
        membership.role = invitation.role
        membership.status = MembershipStatus.ACTIVE.value
        membership.suspended_reason = None
    invitation.status = InvitationStatus.ACCEPTED.value
    invitation.accepted_by_user_id = user.id
    invitation.accepted_at = now
    record_audit(db, action="business.invitation.accepted", resource_type="business_invitation",
                 resource_id=invitation.id, business_id=business.id, actor=user, request=request,
                 metadata={"role": invitation.role})
    db.flush()
    return membership


def decline_invitation(db: Session, *, token: str, user: User, request: Request | None = None) -> BusinessInvitation:
    invitation = _invitation_by_token(db, token)
    user_email = _normalize_email(user.email)
    if not user_email or user_email != invitation.email_normalized:
        _error(db, actor=user, request=request, action="business.invitation.decline_denied",
               business_id=invitation.business_id, reason="email_mismatch", resource_id=invitation.id,
               code=status.HTTP_403_FORBIDDEN,
               detail="Cette invitation est adressée à une autre adresse e-mail.")
    if invitation.status != InvitationStatus.PENDING.value:
        _error(db, actor=user, request=request, action="business.invitation.decline_denied",
               business_id=invitation.business_id, reason=f"status_{invitation.status}",
               resource_id=invitation.id, detail="Cette invitation ne peut plus être refusée.")
    invitation.status = InvitationStatus.DECLINED.value
    invitation.declined_at = _utcnow()
    record_audit(db, action="business.invitation.declined", resource_type="business_invitation",
                 resource_id=invitation.id, business_id=invitation.business_id, actor=user, request=request,
                 metadata={})
    db.flush()
    return invitation


def revoke_invitation(db: Session, *, business: Business, actor: User, invitation_id: str,
                      request: Request | None = None) -> BusinessInvitation:
    invitation = db.get(BusinessInvitation, invitation_id)
    if invitation is None or invitation.business_id != business.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")
    if invitation.status != InvitationStatus.PENDING.value:
        _error(db, actor=actor, request=request, action="business.invitation.revoke_denied",
               business_id=business.id, reason=f"status_{invitation.status}", resource_id=invitation.id,
               detail="Seule une invitation en attente peut être révoquée.")
    invitation.status = InvitationStatus.REVOKED.value
    invitation.revoked_at = _utcnow()
    record_audit(db, action="business.invitation.revoked", resource_type="business_invitation",
                 resource_id=invitation.id, business_id=business.id, actor=actor, request=request,
                 metadata={"email": invitation.email_normalized})
    db.flush()
    return invitation


def serialize_invitation(invitation: BusinessInvitation, *, token: str | None = None) -> dict:
    data = {
        "invitation_id": invitation.id, "email": invitation.email_normalized,
        "role": invitation.role, "status": invitation.status,
        "expires_at": invitation.expires_at.isoformat() if invitation.expires_at else None,
        "created_at": invitation.created_at.isoformat() if invitation.created_at else None,
    }
    if token:
        data["token"] = token
        data["delivery"] = "link_only"
    return data


__all__ = [
    "INVITATION_TTL_DAYS", "ASSIGNABLE_ROLES", "ROLE_PERMISSIONS",
    "ensure_founder_membership", "get_membership", "effective_role",
    "membership_permissions", "has_membership_permission", "active_owner_count",
    "list_members", "serialize_member", "change_role", "suspend_member",
    "reactivate_member", "revoke_member", "revoke_member_sessions_only",
    "create_invitation", "list_invitations", "accept_invitation",
    "decline_invitation", "revoke_invitation", "serialize_invitation",
]
