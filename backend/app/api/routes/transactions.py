from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db, require_permission
from app.core.rbac import Permission
from app.models.finance import Transaction
from app.models.merchant import User
from app.schemas.transaction import TransactionCorrection, TransactionRead
from app.services.authorization_service import get_user_business_ids, require_business_access, require_resource_business_access
from app.services.transaction_service import TransactionServiceError, correct_transaction

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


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
