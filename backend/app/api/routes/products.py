from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db
from app.api.pagination import page_limit, page_offset
from app.core.rbac import Permission
from app.models.catalog import Category, Product
from app.models.merchant import User
from app.schemas.catalog import ProductCreate, ProductRead, ProductUpdate
from app.services.authorization_service import (
    require_membership_permission,
    require_resource_business_access,
    resolve_business_id,
    scope_to_authorized_businesses,
)
from app.services.stock_service import set_initial_quantity

router = APIRouter(prefix="/api/products", tags=["products"])


def _normalize_name(value: str) -> str:
    return " ".join(value.strip().split()).lower()


def _validate_category_for_business(db: Session, current_user: User, business_id: str, category_id: str) -> Category:
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")
    # Must belong to same business; do not leak other-business existence
    if category.business_id != business_id:
        raise HTTPException(status_code=404, detail="Category not found")
    require_resource_business_access(db, current_user, category.business_id)
    return category


@router.get("", response_model=list[ProductRead])
def list_products(
    business_id: str | None = None,
    category_id: str | None = None,
    include_inactive: bool = False,
    limit: int = Depends(page_limit),
    offset: int = Depends(page_offset),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> list[ProductRead]:
    stmt = scope_to_authorized_businesses(
        select(Product).order_by(Product.created_at.desc()),
        model=Product,
        db=db,
        user=current_user,
        business_id=business_id,
    )
    if stmt is None:
        return []
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if not include_inactive:
        stmt = stmt.where(Product.is_active.is_(True))
    rows = db.execute(stmt.offset(offset).limit(limit)).scalars().all()
    return [ProductRead.model_validate(r) for r in rows]


@router.post("", response_model=ProductRead, status_code=201)
def create_product(
    payload: ProductCreate,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> ProductRead:
    target_business_id = resolve_business_id(db, current_user, business_id)
    require_membership_permission(db, current_user, target_business_id, Permission.FINANCE_WRITE)
    if payload.category_id:
        _validate_category_for_business(db, current_user, target_business_id, payload.category_id)

    track_stock = bool(payload.track_stock or payload.initial_quantity is not None)
    product = Product(
        business_id=target_business_id,
        category_id=payload.category_id,
        name=payload.name,
        normalized_name=_normalize_name(payload.name),
        unit=payload.unit,
        purchase_price=payload.purchase_price,
        sale_price=payload.sale_price,
        image_url=payload.image_url,
        track_stock=track_stock,
        quantity=Decimal("0"),
    )
    db.add(product)
    db.flush()
    # Stock initial tracé (mouvement IN « Stock initial »), dans la même
    # transaction que la création du produit.
    if track_stock and payload.initial_quantity is not None and payload.initial_quantity > 0:
        set_initial_quantity(
            db,
            product=product,
            quantity=payload.initial_quantity,
            unit_cost=payload.purchase_price,
        )
    db.commit()
    db.refresh(product)
    return ProductRead.model_validate(product)


@router.get("/{product_id}", response_model=ProductRead)
def get_product(
    product_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> ProductRead:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    require_resource_business_access(db, current_user, product.business_id)
    return ProductRead.model_validate(product)


@router.patch("/{product_id}", response_model=ProductRead)
def update_product(
    product_id: str,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> ProductRead:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    require_resource_business_access(db, current_user, product.business_id)
    require_membership_permission(db, current_user, product.business_id, Permission.FINANCE_WRITE)

    if "category_id" in payload.model_fields_set:
        if payload.category_id is None:
            product.category_id = None
        else:
            _validate_category_for_business(db, current_user, product.business_id, payload.category_id)
            product.category_id = payload.category_id
    if payload.name is not None:
        product.name = payload.name
        product.normalized_name = _normalize_name(payload.name)
    if payload.unit is not None:
        product.unit = payload.unit
    if "purchase_price" in payload.model_fields_set:
        product.purchase_price = payload.purchase_price
    if "sale_price" in payload.model_fields_set:
        product.sale_price = payload.sale_price
    if "image_url" in payload.model_fields_set:
        product.image_url = payload.image_url
    if "track_stock" in payload.model_fields_set and payload.track_stock is not None:
        product.track_stock = payload.track_stock
    if "quantity" in payload.model_fields_set and payload.quantity is not None:
        # Toute quantité doit passer par un mouvement tracé (entrée/sortie
        # de stock motivée) : un PATCH nu écrirait un stock sans historique.
        raise HTTPException(
            status_code=422,
            detail=(
                "La quantité se modifie par un mouvement tracé : enregistre un "
                "mouvement d'entrée ou de sortie de stock pour ce produit "
                "(avec le motif), plutôt que de changer la quantité directement."
            ),
        )
    if payload.is_active is not None:
        product.is_active = payload.is_active

    db.commit()
    db.refresh(product)
    return ProductRead.model_validate(product)


@router.delete("/{product_id}", response_model=ProductRead)
def deactivate_product(
    product_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> ProductRead:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    require_resource_business_access(db, current_user, product.business_id)
    require_membership_permission(db, current_user, product.business_id, Permission.FINANCE_WRITE)
    product.is_active = False
    db.commit()
    db.refresh(product)
    return ProductRead.model_validate(product)
