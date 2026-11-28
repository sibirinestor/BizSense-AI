from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db, require_permission
from app.core.rbac import Permission
from app.models.finance import Transaction
from app.models.merchant import User
from app.schemas.transaction import (
    TransactionCancellation,
    TransactionCorrection,
    TransactionCreate,
    TransactionRead,
)
from app.services.authorization_service import get_user_business_ids, require_business_access, require_resource_business_access
from app.services.transaction_service import (
    TransactionServiceError,
    cancel_transaction,
    correct_transaction,
    create_manual_transaction,
)

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


def _resolve_business_id(db: Session, current_user: User, business_id: str | None) -> str:
    if business_id:
        require_business_access(db, current_user, business_id)
        return business_id
    business_ids = get_user_business_ids(db, current_user)
    if not business_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business_ids[0]


@router.post("", response_model=TransactionRead, status_code=status.HTTP_201_CREATED)
def create_transaction_endpoint(
    payload: TransactionCreate,
    request: Request,
    response: Response,
    business_id: str | None = None,
    idempotency_key: str = Header(
        ..., alias="Idempotency-Key", min_length=8, max_length=255
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> TransactionRead:
    resolved_business_id = _resolve_business_id(db, current_user, business_id)
    try:
        tx, created = create_manual_transaction(
            db,
            business_id=resolved_business_id,
            payload=payload,
            idempotency_key=idempotency_key,
            actor=current_user,
            request=request,
        )
    except TransactionServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(tx)
    if not created:
        response.status_code = status.HTTP_200_OK
    return TransactionRead.model_validate(tx)


@router.get("", response_model=list[TransactionRead])
def list_transactions(
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> list[TransactionRead]:
    stmt = select(Transaction).order_by(Transaction.created_at.desc())
    if business_id:
        require_business_access(db, current_user, business_id)
        stmt = stmt.where(Transaction.business_id == business_id)
    else:
        business_ids = get_user_business_ids(db, current_user)
        if not business_ids:
            return []
        stmt = stmt.where(Transaction.business_id.in_(business_ids))
    txs = db.execute(stmt).scalars().all()
    return [TransactionRead.model_validate(tx) for tx in txs]


@router.post("/{transaction_id}/correct", response_model=TransactionRead)
def correct_transaction_endpoint(
    transaction_id: str,
    payload: TransactionCorrection,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> TransactionRead:
    tx = db.get(Transaction, transaction_id)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    require_resource_business_access(db, current_user, tx.business_id)
    try:
        correct_transaction(
            db, transaction=tx, payload=payload, actor=current_user, request=request
        )
    except TransactionServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(tx)
    return TransactionRead.model_validate(tx)


@router.post("/{transaction_id}/cancel", response_model=TransactionRead)
def cancel_transaction_endpoint(
    transaction_id: str,
    payload: TransactionCancellation,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> TransactionRead:
    tx = db.get(Transaction, transaction_id)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    require_resource_business_access(db, current_user, tx.business_id)
    try:
        cancel_transaction(
            db, transaction=tx, payload=payload, actor=current_user, request=request
        )
    except TransactionServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(tx)
    return TransactionRead.model_validate(tx)


@router.get("/{transaction_id}", response_model=TransactionRead)
def get_transaction(
    transaction_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> TransactionRead:
    tx = db.get(Transaction, transaction_id)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    require_resource_business_access(db, current_user, tx.business_id)
    return TransactionRead.model_validate(tx)
