from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db
from app.api.pagination import page_limit, page_offset
from app.core.rbac import Permission
from app.models.catalog import Category, Product
from app.models.merchant import User
from app.schemas.amounts import MAX_MONEY_AMOUNT, MAX_QUANTITY
from app.schemas.catalog import ProductCreate, ProductRead, ProductUpdate
from app.services.authorization_service import (
    require_membership_permission,
    require_resource_business_access,
    resolve_business_id,
    scope_to_authorized_businesses,
)
from app.services.stock_service import (
    StockServiceError,
    create_traced_movement,
    set_initial_quantity,
)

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


class TracedStockMovementCreate(BaseModel):
    """Ajustement de stock tracé : delta explicite OU quantité cible.

    Un seul mode à la fois : ``movement_type`` + ``quantity`` (delta, le
    signe est porté par ``in``/``out`` comme les mouvements existants), ou
    ``set_quantity_to`` (comptage d'inventaire, delta calculé sous verrou).
    Le motif est requis : c'est la trace métier du mouvement.
    """

    model_config = ConfigDict(extra="forbid")

    movement_type: Literal["in", "out"] | None = None
    quantity: Decimal | None = Field(default=None, gt=0, le=MAX_QUANTITY)
    set_quantity_to: Decimal | None = Field(default=None, ge=0, le=MAX_QUANTITY)
    reason: str = Field(..., min_length=1, max_length=255)
    reference_id: str | None = Field(default=None, max_length=36)
    reference_type: str | None = Field(default=None, max_length=32)
    unit_cost: int | None = Field(default=None, ge=0, le=MAX_MONEY_AMOUNT)
    occurred_at: datetime | None = None

    @field_validator("reason")
    @classmethod
    def _validate_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("reason is required")
        return cleaned

    @field_validator("reference_id", "reference_type")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @model_validator(mode="after")
    def _exactly_one_mode(self) -> "TracedStockMovementCreate":
        if self.set_quantity_to is not None:
            if self.movement_type is not None or self.quantity is not None:
                raise ValueError("Provide either movement_type+quantity or set_quantity_to, not both")
        elif self.movement_type is None or self.quantity is None:
            raise ValueError("movement_type and quantity are required, or provide set_quantity_to")
        return self


class TracedStockMovementRead(BaseModel):
    """Mouvement créé + stock résultant. ``actor_user_id`` est l'acteur
    authentifié tracé dans le journal d'audit du mouvement (``StockMovement``
    n'a pas de colonne acteur ; voir ``create_traced_movement``)."""

    id: str
    business_id: str
    product_id: str
    movement_type: str
    quantity: Decimal
    unit_cost: int | None = None
    reason: str | None = None
    reference_type: str | None = None
    reference_id: str | None = None
    occurred_at: datetime
    created_at: datetime
    quantity_after: Decimal
    actor_user_id: str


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
        purchase_unit=payload.purchase_unit,
        sale_unit=payload.sale_unit,
        units_per_package=payload.units_per_package,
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


@router.post(
    "/{product_id}/stock-movements",
    response_model=TracedStockMovementRead,
    status_code=201,
)
def create_stock_movement(
    product_id: str,
    payload: TracedStockMovementCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> TracedStockMovementRead:
    """Enregistre un ajustement de stock tracé (perte, casse, comptage, réception).

    Même garde que les écritures produit : accès business (404 sans fuite
    pour un tiers), puis permission d'adhésion ``FINANCE_WRITE`` (403 pour
    un viewer). Le verrou produit et le calcul du delta sont dans
    ``create_traced_movement`` ; aucun PATCH nu de quantité n'est ajouté.
    """
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    require_resource_business_access(db, current_user, product.business_id)
    require_membership_permission(db, current_user, product.business_id, Permission.FINANCE_WRITE)

    try:
        movement = create_traced_movement(
            db,
            product=product,
            actor=current_user,
            request=request,
            movement_type=payload.movement_type,
            quantity=payload.quantity,
            set_quantity_to=payload.set_quantity_to,
            reason=payload.reason,
            unit_cost=payload.unit_cost,
            occurred_at=payload.occurred_at,
            reference_id=payload.reference_id,
            reference_type=payload.reference_type,
        )
    except StockServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    quantity_after = Decimal(str(product.quantity))
    db.commit()
    db.refresh(movement)
    return TracedStockMovementRead(
        id=movement.id,
        business_id=movement.business_id,
        product_id=movement.product_id,
        movement_type=movement.movement_type,
        quantity=Decimal(str(movement.quantity)),
        unit_cost=movement.unit_cost,
        reason=movement.reason,
        reference_type=movement.reference_type,
        reference_id=movement.reference_id,
        occurred_at=movement.occurred_at,
        created_at=movement.created_at,
        quantity_after=quantity_after,
        actor_user_id=current_user.id,
    )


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

    # Conditionnement : valider le trio résultant avant toute modification
    # persistée (un facteur seul serait une conversion devinée).
    packaging_fields = {"purchase_unit", "sale_unit", "units_per_package"}
    if packaging_fields & payload.model_fields_set:
        merged = {
            field: (
                getattr(payload, field)
                if field in payload.model_fields_set
                else getattr(product, field)
            )
            for field in packaging_fields
        }
        if merged["units_per_package"] is not None and not (
            merged["purchase_unit"] and merged["sale_unit"]
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    "Le conditionnement est incomplet : indiquez l'unité "
                    "d'achat et l'unité de vente avec le nombre d'unités "
                    "par conditionnement, ou retirez les trois valeurs."
                ),
            )
        for field, value in merged.items():
            setattr(product, field, value)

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
