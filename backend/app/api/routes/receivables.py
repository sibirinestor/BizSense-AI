from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.merchant import User
from app.schemas.receivable import ReceivableRead, ReceivableRepaymentRead, RepaymentCreate
from app.schemas.transaction import TransactionRead
from app.services.authorization_service import get_user_business_ids, require_business_access
from app.services.receivable_service import (
    ReceivableServiceError,
    get_receivable,
    list_receivables,
    repay_receivable,
)

router = APIRouter(prefix="/api/receivables", tags=["receivables"])


def _resolve_business_id(db: Session, current_user: User, business_id: str | None) -> str:
    if business_id:
        require_business_access(db, current_user, business_id)
        return business_id
    business_ids = get_user_business_ids(db, current_user)
    if not business_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business_ids[0]


def _receivable_or_404(db: Session, current_user: User, receivable_id: str):
    business_ids = get_user_business_ids(db, current_user)
    if not business_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Créance introuvable.")
    try:
        return get_receivable(db, business_id=business_ids[0], receivable_id=receivable_id)
    except ReceivableServiceError:
        # Try other owned businesses without exposing cross-business existence.
        for business_id in business_ids[1:]:
            try:
                return get_receivable(db, business_id=business_id, receivable_id=receivable_id)
            except ReceivableServiceError:
                continue
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Créance introuvable.")


@router.get("", response_model=list[ReceivableRead])
def list_receivables_endpoint(
    business_id: str | None = None,
    status_filter: Literal["open", "partially_paid", "settled"] | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> list[ReceivableRead]:
    resolved = _resolve_business_id(db, current_user, business_id)
    rows = list_receivables(db, business_id=resolved, status=status_filter)
    return [ReceivableRead.model_validate(row) for row in rows]


@router.get("/{receivable_id}", response_model=ReceivableRead)
def get_receivable_endpoint(
    receivable_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> ReceivableRead:
    return ReceivableRead.model_validate(_receivable_or_404(db, current_user, receivable_id))


@router.post("/{receivable_id}/repayments", response_model=ReceivableRepaymentRead, status_code=status.HTTP_201_CREATED)
def repay_receivable_endpoint(
    receivable_id: str,
    payload: RepaymentCreate,
    request: Request,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=255),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> ReceivableRepaymentRead:
    receivable = _receivable_or_404(db, current_user, receivable_id)
    try:
        transaction, updated, created = repay_receivable(
            db,
            receivable=receivable,
            payload=payload,
            idempotency_key=idempotency_key,
            actor=current_user,
            request=request,
        )
    except ReceivableServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(updated)
    if not created:
        response.status_code = status.HTTP_200_OK
    return ReceivableRepaymentRead(
        transaction=TransactionRead.model_validate(transaction),
        receivable=ReceivableRead.model_validate(updated),
        idempotent_replay=not created,
    )
