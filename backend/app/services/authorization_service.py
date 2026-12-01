from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models.merchant import Business, User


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
    return business is not None and business.owner_user_id == user.id


def require_business_access(db: Session, user: User, business_id: str) -> Business:
    business = db.get(Business, business_id)
    if business is None or business.owner_user_id != user.id:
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
    business_ids = get_user_business_ids(db, user)
    if not business_ids:
        return None
    return stmt.where(model.business_id.in_(business_ids))


def resolve_business_id(db: Session, user: User, business_id: str | None) -> str:
    """Résout le commerce ciblé par une requête marchand.

    Un identifiant explicite est vérifié avant usage ; sans identifiant, le
    premier commerce possédé par l'utilisateur est retenu. L'absence de
    commerce reste indiscernable d'un commerce inexistant (404).
    """
    if business_id:
        require_business_access(db, user, business_id)
        return business_id
    business_ids = get_user_business_ids(db, user)
    if not business_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business_ids[0]
