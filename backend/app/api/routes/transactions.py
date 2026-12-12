from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db, require_permission
from app.api.pagination import page_limit, page_offset
from app.core.rbac import Permission
from app.models.finance import Transaction, TransactionCorrection as TransactionCorrectionModel
from app.models.merchant import User
from app.schemas.transaction import (
    TransactionCancellation,
    TransactionCorrection,
    TransactionCorrectionRead,
    TransactionCreate,
    TransactionRead,
)
from app.services.authorization_service import (
    require_membership_permission,
    require_resource_business_access,
    resolve_business_id,
    scope_to_authorized_businesses,
)
from app.services.financial_calendar import end_of_day, start_of_day
from app.services.transaction_service import (
    TransactionServiceError,
    cancel_transaction,
    correct_transaction,
    create_manual_transaction,
)

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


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
    resolved_business_id = resolve_business_id(db, current_user, business_id)
    require_membership_permission(
        db, current_user, resolved_business_id, Permission.FINANCE_WRITE
    )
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
    occurred_from: date | None = None,
    occurred_to: date | None = None,
    limit: int = Depends(page_limit),
    offset: int = Depends(page_offset),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> list[TransactionRead]:
    stmt = scope_to_authorized_businesses(
        select(Transaction).order_by(Transaction.created_at.desc()),
        model=Transaction,
        db=db,
        user=current_user,
        business_id=business_id,
    )
    if stmt is None:
        return []
    if occurred_from is not None:
        stmt = stmt.where(Transaction.occurred_at >= start_of_day(occurred_from))
    if occurred_to is not None:
        stmt = stmt.where(Transaction.occurred_at <= end_of_day(occurred_to))
    txs = db.execute(stmt.offset(offset).limit(limit)).scalars().all()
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
    require_membership_permission(db, current_user, tx.business_id, Permission.FINANCE_WRITE)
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
    require_membership_permission(db, current_user, tx.business_id, Permission.FINANCE_WRITE)
    try:
        reversal = cancel_transaction(
            db, transaction=tx, payload=payload, actor=current_user, request=request
        )
    except TransactionServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(reversal)
    return TransactionRead.model_validate(reversal)


@router.get("/{transaction_id}/corrections", response_model=list[TransactionCorrectionRead])
def list_transaction_corrections(
    transaction_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> list[TransactionCorrectionRead]:
    tx = db.get(Transaction, transaction_id)
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    require_resource_business_access(db, current_user, tx.business_id)
    rows = db.execute(
        select(TransactionCorrectionModel)
        .where(TransactionCorrectionModel.transaction_id == transaction_id)
        .order_by(TransactionCorrectionModel.corrected_at.asc())
    ).scalars().all()
    return [TransactionCorrectionRead.model_validate(row) for row in rows]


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
