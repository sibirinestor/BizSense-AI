from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.api.pagination import page_limit, page_offset
from app.core.rbac import Permission
from app.models.merchant import User
from app.schemas.receivable import CustomerCreate, CustomerRead
from app.services.authorization_service import require_membership_permission, resolve_business_id
from app.services.receivable_service import (
    ReceivableServiceError,
    create_customer,
    list_customers,
)

router = APIRouter(prefix="/api/customers", tags=["customers"])


@router.get("", response_model=list[CustomerRead])
def list_customer_endpoint(
    business_id: str | None = None,
    search: str | None = Query(
        default=None,
        max_length=160,
        description="Filtre insensible à la casse sur le nom du client.",
    ),
    limit: int = Depends(page_limit),
    offset: int = Depends(page_offset),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> list[CustomerRead]:
    resolved = resolve_business_id(db, current_user, business_id)
    return [
        CustomerRead.model_validate(c)
        for c in list_customers(
            db, business_id=resolved, search=search, limit=limit, offset=offset
        )
    ]


@router.post("", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
def create_customer_endpoint(
    payload: CustomerCreate,
    request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> CustomerRead:
    resolved = resolve_business_id(db, current_user, business_id)
    require_membership_permission(db, current_user, resolved, Permission.FINANCE_WRITE)
    try:
        customer = create_customer(
            db, business_id=resolved, payload=payload, actor=current_user, request=request
        )
    except ReceivableServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    db.commit()
    db.refresh(customer)
    return CustomerRead.model_validate(customer)
