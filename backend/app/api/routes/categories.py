from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db
from app.models.catalog import Category
from app.models.merchant import User
from app.schemas.catalog import CategoryCreate, CategoryRead, CategoryUpdate
from app.services.authorization_service import (
    require_resource_business_access,
    resolve_business_id,
    scope_to_authorized_businesses,
)

router = APIRouter(prefix="/api/categories", tags=["categories"])


@router.get("", response_model=list[CategoryRead])
def list_categories(
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> list[CategoryRead]:
    stmt = scope_to_authorized_businesses(
        select(Category).order_by(Category.created_at.desc()),
        model=Category,
        db=db,
        user=current_user,
        business_id=business_id,
    )
    if stmt is None:
        return []
    rows = db.execute(stmt).scalars().all()
    return [CategoryRead.model_validate(r) for r in rows]


@router.post("", response_model=CategoryRead, status_code=201)
def create_category(
    payload: CategoryCreate,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> CategoryRead:
    target_business_id = resolve_business_id(db, current_user, business_id)
    category = Category(business_id=target_business_id, name=payload.name)
    db.add(category)
    db.commit()
    db.refresh(category)
    return CategoryRead.model_validate(category)


@router.patch("/{category_id}", response_model=CategoryRead)
def update_category(
    category_id: str,
    payload: CategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> CategoryRead:
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    require_resource_business_access(db, current_user, category.business_id)

    if payload.name is not None:
        category.name = payload.name
    if payload.is_active is not None:
        category.is_active = payload.is_active
    db.commit()
    db.refresh(category)
    return CategoryRead.model_validate(category)


@router.delete("/{category_id}", response_model=CategoryRead)
def deactivate_category(
    category_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> CategoryRead:
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    require_resource_business_access(db, current_user, category.business_id)
    category.is_active = False
    db.commit()
    db.refresh(category)
    return CategoryRead.model_validate(category)
