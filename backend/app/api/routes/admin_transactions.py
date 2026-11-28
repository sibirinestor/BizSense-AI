from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.rbac import Permission
from app.models.enums import TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import Business
from app.services.admin_pii import redact_sensitive_text
from app.services.admin_query_service import paginate, pagination_meta

router = APIRouter(prefix="/api/admin/transactions", tags=["admin-transactions"])


def _iso(value):
    return value.isoformat() if value is not None else None


def _channel(transaction: Transaction) -> str:
    return "whatsapp" if transaction.source_message_id else "web"


def _transaction_dict(db: Session, transaction: Transaction) -> dict[str, Any]:
    business = db.get(Business, transaction.business_id)
    return {
        "id": transaction.id,
        "occurred_at": _iso(transaction.occurred_at),
        "type": transaction.type.value
        if isinstance(transaction.type, TransactionType)
        else str(transaction.type),
        "amount": transaction.amount,
        "currency": transaction.currency,
        "payment_method": transaction.payment_method.value
        if hasattr(transaction.payment_method, "value")
        else str(transaction.payment_method),
        "category": transaction.category,
        "description": redact_sensitive_text(transaction.description),
        "status": transaction.status.value
        if isinstance(transaction.status, TransactionStatus)
        else str(transaction.status),
        "account_id": transaction.account_id,
        "business_id": transaction.business_id,
        "business_name": business.name if business else None,
        "channel": _channel(transaction),
        "reference": redact_sensitive_text(transaction.idempotency_key),
    }


@router.get("")
def list_transactions(
    business_id: str | None = None,
    type_filter: str | None = Query(default=None),
    tx_type_alias: str | None = Query(default=None, alias="type"),
    channel: str | None = None,
    status_filter: str | None = Query(default=None),
    tx_status_alias: str | None = Query(default=None, alias="status"),
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 25,
    _admin=Depends(require_admin_permission(Permission.ADMIN_TRANSACTION_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(Transaction)
    if business_id:
        stmt = stmt.where(Transaction.business_id == business_id)

    raw_type = type_filter if type_filter is not None else tx_type_alias
    if type_filter is not None and tx_type_alias is not None and type_filter != tx_type_alias:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown transaction type")
    if raw_type is not None:
        try:
            tx_type = TransactionType(raw_type)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown transaction type")
        stmt = stmt.where(Transaction.type == tx_type)

    raw_status = status_filter if status_filter is not None else tx_status_alias
    if status_filter is not None and tx_status_alias is not None and status_filter != tx_status_alias:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown transaction status")
    if raw_status is not None:
        try:
            tx_status = TransactionStatus(raw_status)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown transaction status")
        stmt = stmt.where(Transaction.status == tx_status)
    if channel in {"whatsapp", "web"}:
        if channel == "whatsapp":
            stmt = stmt.where(Transaction.source_message_id.is_not(None))
        else:
            stmt = stmt.where(Transaction.source_message_id.is_(None))
    if date_from is not None:
        stmt = stmt.where(func.date(Transaction.occurred_at) >= date_from)
    if date_to is not None:
        stmt = stmt.where(func.date(Transaction.occurred_at) <= date_to)
    stmt = stmt.order_by(Transaction.occurred_at.desc())

    transactions, total = paginate(db, stmt, page, page_size)
    return {
        "items": [_transaction_dict(db, transaction) for transaction in transactions],
        "pagination": pagination_meta(page, page_size, total),
    }


@router.get("/{transaction_id}")
def get_transaction(
    transaction_id: str,
    _admin=Depends(require_admin_permission(Permission.ADMIN_TRANSACTION_READ)),
    db: Session = Depends(get_db),
):
    transaction = db.get(Transaction, transaction_id)
    if transaction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    return _transaction_dict(db, transaction)
