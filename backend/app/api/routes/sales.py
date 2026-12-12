from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_db, require_permission
from app.api.pagination import page_limit, page_offset
from app.core.rbac import Permission
from app.models.merchant import User
from app.models.sales import Sale
from app.schemas.sale import SaleConfirm, SaleCreate, SaleRead, SaleUpdate
from app.services.authorization_service import (
    require_membership_permission,
    require_resource_business_access,
    resolve_business_id,
    scope_to_authorized_businesses,
)
from app.services.audit_service import record_audit
from app.services.sale_service import cancel_sale, confirm_sale, create_sale, update_pending_sale

router = APIRouter(prefix="/api/sales", tags=["sales"])


def _get_sale_or_404(db: Session, current_user: User, sale_id: str) -> Sale:
    sale = db.execute(select(Sale).options(selectinload(Sale.lines)).where(Sale.id == sale_id)).scalar_one_or_none()
    if sale is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sale not found")
    # Ownership is checked on the resource's business, never trusted from the client.
    require_resource_business_access(db, current_user, sale.business_id)
    return sale


@router.post("", response_model=SaleRead, status_code=status.HTTP_201_CREATED)
def create_sale_endpoint(
    payload: SaleCreate,
    request: Request,
    response: Response,
    business_id: str | None = None,
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key", min_length=8, max_length=255
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> SaleRead:
    resolved_business_id = resolve_business_id(db, current_user, business_id)
    require_membership_permission(
        db, current_user, resolved_business_id, Permission.FINANCE_WRITE
    )

    # Rejeu d'une même requête : renvoyer la vente déjà créée plutôt que d'en
    # créer une seconde (double clic, retry réseau, proxy).
    if idempotency_key:
        existing = db.execute(
            select(Sale).where(
                Sale.business_id == resolved_business_id,
                Sale.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            response.status_code = status.HTTP_200_OK
            return _get_sale_or_404(db, current_user, existing.id)

    result = create_sale(db, business_id=resolved_business_id, payload=payload)
    if not result.ok or result.sale is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.error or "Invalid sale")
    if idempotency_key:
        result.sale.idempotency_key = idempotency_key
    record_audit(
        db,
        action="sale.create",
        resource_type="sale",
        resource_id=result.sale.id,
        business_id=resolved_business_id,
        actor=current_user,
        request=request,
        metadata={
            "total_amount": result.sale.total_amount,
            "amount_paid": result.sale.amount_paid,
            "amount_due": result.sale.amount_due,
        },
    )
    try:
        db.commit()
    except IntegrityError:
        # Course entre deux requêtes identiques : la contrainte d'unicité a
        # gagné, on renvoie la vente effectivement enregistrée.
        db.rollback()
        if not idempotency_key:
            raise
        existing = db.execute(
            select(Sale).where(
                Sale.business_id == resolved_business_id,
                Sale.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is None:
            raise
        response.status_code = status.HTTP_200_OK
        return _get_sale_or_404(db, current_user, existing.id)
    return _get_sale_or_404(db, current_user, result.sale.id)


@router.get("", response_model=list[SaleRead])
def list_sales(
    business_id: str | None = None,
    limit: int = Depends(page_limit),
    offset: int = Depends(page_offset),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> list[SaleRead]:
    stmt = scope_to_authorized_businesses(
        select(Sale)
        .options(selectinload(Sale.lines))
        .order_by(Sale.sale_date.desc(), Sale.created_at.desc()),
        model=Sale,
        db=db,
        user=current_user,
        business_id=business_id,
    )
    if stmt is None:
        return []
    return list(db.execute(stmt.offset(offset).limit(limit)).scalars().all())


@router.get("/{sale_id}", response_model=SaleRead)
def get_sale(
    sale_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> SaleRead:
    return _get_sale_or_404(db, current_user, sale_id)


@router.patch("/{sale_id}", response_model=SaleRead)
def patch_sale(
    sale_id: str,
    payload: SaleUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> SaleRead:
    sale = _get_sale_or_404(db, current_user, sale_id)
    require_membership_permission(db, current_user, sale.business_id, Permission.FINANCE_WRITE)
    result = update_pending_sale(db, sale=sale, payload=payload)
    if not result.ok:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT if result.conflict else status.HTTP_400_BAD_REQUEST,
            detail=result.error or "Invalid sale update",
        )
    record_audit(
        db,
        action="sale.update",
        resource_type="sale",
        resource_id=sale.id,
        business_id=sale.business_id,
        actor=current_user,
        request=request,
        metadata={"changed_fields": sorted(payload.model_fields_set)},
    )
    db.commit()
    return _get_sale_or_404(db, current_user, sale_id)


@router.post("/{sale_id}/confirm", response_model=SaleRead)
def confirm_sale_endpoint(
    sale_id: str,
    request: Request,
    payload: SaleConfirm | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> SaleRead:
    sale = _get_sale_or_404(db, current_user, sale_id)
    require_membership_permission(db, current_user, sale.business_id, Permission.FINANCE_WRITE)
    result = confirm_sale(db, sale=sale, payment_method=payload.payment_method if payload else None)
    if not result.ok:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT if result.conflict else status.HTTP_400_BAD_REQUEST,
            detail=result.error or "Sale cannot be confirmed",
        )
    record_audit(
        db,
        action="sale.confirm",
        resource_type="sale",
        resource_id=sale.id,
        business_id=sale.business_id,
        actor=current_user,
        request=request,
        metadata={
            "total_amount": sale.total_amount,
            "amount_paid": sale.amount_paid,
            "amount_due": sale.amount_due,
            "transaction_ids": [tx.id for tx in result.transactions],
        },
    )
    db.commit()
    return _get_sale_or_404(db, current_user, sale_id)


@router.post("/{sale_id}/cancel", response_model=SaleRead)
def cancel_sale_endpoint(
    sale_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> SaleRead:
    sale = _get_sale_or_404(db, current_user, sale_id)
    require_membership_permission(db, current_user, sale.business_id, Permission.FINANCE_WRITE)
    result = cancel_sale(db, sale=sale)
    if not result.ok:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT if result.conflict else status.HTTP_400_BAD_REQUEST,
            detail=result.error or "Sale cannot be cancelled",
        )
    record_audit(
        db,
        action="sale.cancel",
        resource_type="sale",
        resource_id=sale.id,
        business_id=sale.business_id,
        actor=current_user,
        request=request,
    )
    db.commit()
    return _get_sale_or_404(db, current_user, sale_id)
