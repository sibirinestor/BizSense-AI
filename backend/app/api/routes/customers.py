from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.merchant import User
from app.schemas.receivable import CustomerCreate, CustomerRead
from app.services.authorization_service import get_user_business_ids, require_business_access
from app.services.receivable_service import (
    ReceivableServiceError,
    create_customer,
    list_customers,
)

router = APIRouter(prefix="/api/customers", tags=["customers"])


def _resolve_business_id(db: Session, current_user: User, business_id: str | None) -> str:
    if business_id:
        require_business_access(db, current_user, business_id)
        return business_id
    business_ids = get_user_business_ids(db, current_user)
    if not business_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business_ids[0]


@router.get("", response_model=list[CustomerRead])
def list_customer_endpoint(
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> list[CustomerRead]:
    resolved = _resolve_business_id(db, current_user, business_id)
    return [CustomerRead.model_validate(c) for c in list_customers(db, business_id=resolved)]


@router.post("", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
def create_customer_endpoint(
    payload: CustomerCreate,
    request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> CustomerRead:
    resolved = _resolve_business_id(db, current_user, business_id)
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
