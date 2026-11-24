from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.merchant import Business, User


def get_user_business_ids(db: Session, user: User) -> list[str]:
    rows = db.execute(select(Business.id).where(Business.owner_user_id == user.id)).scalars().all()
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
