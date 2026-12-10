"""Admin du commerce — équipe : membres, invitations, rôles internes (Lot B).

Préfixe `/api/business-team`. Toutes les routes exigent une session marchand
vérifiée et une adhésion active au commerce visé, résolue côté serveur.
La permission d’équipe lue/écrite vient du rôle d’adhésion (pas de
`User.role` plateforme). Aucune modification des transactions marchandes ici.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db
from app.core.rbac import Permission
from app.models.merchant import Business, User
from app.services import business_membership_service as team
from app.services.authorization_service import require_business_access

router = APIRouter(prefix="/api/business-team", tags=["business-team"])


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(..., min_length=3, max_length=255)
    role: str = Field(default="collaborator", max_length=32)
    business_id: str | None = None


class RoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(..., max_length=32)
    reason: str | None = Field(default=None, max_length=500)


class MemberAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=500)


class TokenAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(..., min_length=8, max_length=512)


def _resolve(db: Session, user: User, business_id: str | None, permission: Permission) -> Business:
    """Résout le commerce + vérifie la permission d’adhésion, sinon 403/404."""
    if business_id:
        business = require_business_access(db, user, business_id)
    else:
        from app.services.authorization_service import resolve_business_id

        resolved = resolve_business_id(db, user, None)
        business = db.get(Business, resolved)
        if business is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    if not team.has_membership_permission(db, business=business, user=user, permission=permission):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Team permission denied")
    return business


@router.get("/members")
def list_members(
    business_id: str | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    business = _resolve(db, current_user, business_id, Permission.BUSINESS_MEMBER_READ)
    result = team.list_members(db, business, search=search, page=page, page_size=page_size)
    for item in result["items"]:
        item["is_self"] = item["user_id"] == current_user.id
    return {**result, "business_id": business.id,
            "your_role": team.effective_role(db, business=business, user=current_user)}


@router.post("/members/{user_id}/role")
def change_member_role(
    user_id: str, payload: RoleChange, request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    business = _resolve(db, current_user, business_id, Permission.BUSINESS_MEMBER_WRITE)
    membership = team.change_role(db, business=business, actor=current_user, target_user_id=user_id,
                                  new_role=payload.role, request=request, reason=payload.reason)
    db.commit()
    db.refresh(membership)
    return team.serialize_member(db, business, membership, current_user)


@router.post("/members/{user_id}/suspend")
def suspend_member(
    user_id: str, payload: MemberAction, request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    business = _resolve(db, current_user, business_id, Permission.BUSINESS_MEMBER_WRITE)
    membership = team.suspend_member(db, business=business, actor=current_user, target_user_id=user_id,
                                     reason=payload.reason, request=request)
    db.commit()
    db.refresh(membership)
    return team.serialize_member(db, business, membership, current_user)


@router.post("/members/{user_id}/reactivate")
def reactivate_member(
    user_id: str, request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    business = _resolve(db, current_user, business_id, Permission.BUSINESS_MEMBER_WRITE)
    membership = team.reactivate_member(db, business=business, actor=current_user,
                                        target_user_id=user_id, request=request)
    db.commit()
    db.refresh(membership)
    return team.serialize_member(db, business, membership, current_user)


@router.post("/members/{user_id}/revoke")
def revoke_member(
    user_id: str, payload: MemberAction, request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    business = _resolve(db, current_user, business_id, Permission.BUSINESS_MEMBER_WRITE)
    membership = team.revoke_member(db, business=business, actor=current_user, target_user_id=user_id,
                                    reason=payload.reason, request=request)
    db.commit()
    db.refresh(membership)
    return team.serialize_member(db, business, membership, current_user)


@router.post("/members/{user_id}/revoke-sessions")
def revoke_member_sessions(
    user_id: str, request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    business = _resolve(db, current_user, business_id, Permission.BUSINESS_MEMBER_WRITE)
    team.revoke_member_sessions_only(db, business=business, actor=current_user,
                                     target_user_id=user_id, request=request)
    db.commit()
    return {"ok": True, "user_id": user_id}


@router.get("/invitations")
def list_invitations(
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    business = _resolve(db, current_user, business_id, Permission.BUSINESS_MEMBER_READ)
    rows = team.list_invitations(db, business)
    db.commit()
    return {"items": [team.serialize_invitation(r) for r in rows], "business_id": business.id}


@router.post("/invitations", status_code=status.HTTP_201_CREATED)
def create_invitation(
    payload: InvitationCreate, request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    business = _resolve(db, current_user, business_id or payload.business_id, Permission.BUSINESS_MEMBER_WRITE)
    invitation, token = team.create_invitation(
        db, business=business, actor=current_user, email=payload.email, role=payload.role, request=request
    )
    db.commit()
    db.refresh(invitation)
    # Le jeton en clair n’est retourné qu’ici, à l’owner qui l’a créé.
    # Aucun envoi externe n’est effectué ni prétendu (`delivery: link_only`).
    return team.serialize_invitation(invitation, token=token)


@router.post("/invitations/{invitation_id}/revoke")
def revoke_invitation(
    invitation_id: str, request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    business = _resolve(db, current_user, business_id, Permission.BUSINESS_MEMBER_WRITE)
    invitation = team.revoke_invitation(db, business=business, actor=current_user,
                                        invitation_id=invitation_id, request=request)
    db.commit()
    db.refresh(invitation)
    return team.serialize_invitation(invitation)


@router.post("/invitations/accept")
def accept_invitation(
    payload: TokenAction, request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    membership = team.accept_invitation(db, token=payload.token, user=current_user, request=request)
    business = db.get(Business, membership.business_id)
    db.commit()
    db.refresh(membership)
    return {"ok": True, "business_id": membership.business_id,
            "business_name": business.name if business else None,
            "role": membership.role, "status": membership.status}


@router.post("/invitations/decline")
def decline_invitation(
    payload: TokenAction, request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
):
    invitation = team.decline_invitation(db, token=payload.token, user=current_user, request=request)
    db.commit()
    db.refresh(invitation)
    return team.serialize_invitation(invitation)
