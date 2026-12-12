from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models.merchant import Business, User


def _accessible_business_ids(db: Session, user: User) -> list[str]:
    """Commerces accessibles : fondateur (owner_user_id) + adhésions actives.

    Lot B : un membre invité devient membre du commerce sans changer
    `User.role` global. Les requêtes existantes du fondateur sont inchangées.
    """
    from app.models.membership import BusinessMembership, MembershipStatus

    owned = get_user_business_ids(db, user)
    member_ids = db.execute(
        select(BusinessMembership.business_id)
        .where(
            BusinessMembership.user_id == user.id,
            BusinessMembership.status == MembershipStatus.ACTIVE.value,
        )
        .order_by(BusinessMembership.created_at.asc())
    ).scalars().all()
    merged: list[str] = list(owned)
    for bid in member_ids:
        if bid and bid not in merged:
            merged.append(bid)
    return merged


def get_user_business_ids(db: Session, user: User) -> list[str]:
    """Commerces possédés, du plus ancien au plus récent.

    L'ordre est explicite pour que le commerce par défaut ne dépende pas du
    plan d'exécution SQL lorsque l'utilisateur en possède plusieurs.
    """
    rows = db.execute(
        select(Business.id)
        .where(Business.owner_user_id == user.id)
        .order_by(Business.created_at.asc(), Business.id.asc())
    ).scalars().all()
    return list(rows)


def user_can_access_business(db: Session, user: User, business_id: str) -> bool:
    if not business_id:
        return False
    business = db.get(Business, business_id)
    if business is None:
        return False
    if business.owner_user_id == user.id:
        return True
    return business_id in _accessible_business_ids(db, user)


def require_business_access(db: Session, user: User, business_id: str) -> Business:
    business = db.get(Business, business_id)
    if business is None or not user_can_access_business(db, user, business_id):
        # Do not leak whether the business exists.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business


def require_resource_business_access(db: Session, user: User, resource_business_id: str | None) -> None:
    if not resource_business_id or not user_can_access_business(db, user, resource_business_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")


def scope_to_authorized_businesses(
    stmt: Select,
    *,
    model: type[Any],
    db: Session,
    user: User,
    business_id: str | None,
) -> Select | None:
    """Applique le périmètre des commerces autorisés à une requête de liste.

    Un identifiant explicite est vérifié avant d'être utilisé. Sans identifiant,
    la requête est filtrée en SQL sur tous les commerces possédés ; elle ne
    retourne jamais un résultat global suivi d'un filtrage Python. ``None``
    signifie que l'utilisateur ne possède aucun commerce : l'appelant renvoie
    une collection vide.
    """
    if business_id:
        require_business_access(db, user, business_id)
        return stmt.where(model.business_id == business_id)
    business_ids = _accessible_business_ids(db, user)
    if not business_ids:
        return None
    return stmt.where(model.business_id.in_(business_ids))


def accessible_business_ids(db: Session, user: User) -> list[str]:
    """Commerces accessibles (possédés + adhésions actives), fondateur d'abord."""
    return _accessible_business_ids(db, user)


def require_membership_permission(db: Session, user: User, business_id: str, permission) -> Business:
    """Accès vérifié (404 sans fuite) + permission du rôle d'adhésion.

    Le fondateur est implicitement `owner`. Un membre invité `viewer` ne
    passe pas les écritures finance même si son rôle global hérite des
    permissions marchandes historiques.
    """
    business = require_business_access(db, user, business_id)
    from app.services.business_membership_service import has_membership_permission

    if not has_membership_permission(db, business=business, user=user, permission=permission):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied")
    return business


def resolve_business_id(db: Session, user: User, business_id: str | None) -> str:
    """Résout le commerce ciblé par une requête marchand.

    Un identifiant explicite est vérifié avant usage ; sans identifiant, le
    premier commerce possédé par l'utilisateur est retenu. L'absence de
    commerce reste indiscernable d'un commerce inexistant (404).
    """
    if business_id:
        require_business_access(db, user, business_id)
        return business_id
    business_ids = _accessible_business_ids(db, user)
    if not business_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business_ids[0]
