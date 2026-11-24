from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.merchant import User
from app.schemas.receivable import CustomerCreate, RepaymentCreate
from app.services.audit_service import record_audit
from app.services.confirmation_service import get_or_create_default_account


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


class ReceivableServiceError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def create_customer(
    db: Session,
    *,
    business_id: str,
    payload: CustomerCreate,
    actor: User,
    request: Request | None = None,
) -> Customer:
    normalized = normalize_name(payload.name)
    existing = db.execute(
        select(Customer).where(
            Customer.business_id == business_id,
            Customer.normalized_name == normalized,
        )
    ).scalars().first()
    if existing is not None:
        raise ReceivableServiceError("Un client avec ce nom existe déjà.", status_code=409)

    customer = Customer(
        business_id=business_id,
        name=payload.name,
        normalized_name=normalized,
        phone_number=payload.phone_number,
    )
    db.add(customer)
    db.flush()
    record_audit(
        db,
        action="customer.create",
        resource_type="customer",
        resource_id=customer.id,
        business_id=business_id,
        actor=actor,
        request=request,
        metadata={"name": customer.name},
    )
    return customer


def list_customers(db: Session, *, business_id: str, limit: int = 200) -> list[Customer]:
    return list(
        db.execute(
            select(Customer)
            .where(Customer.business_id == business_id)
            .order_by(Customer.name.asc())
            .limit(limit)
        ).scalars().all()
    )


def get_receivable(db: Session, *, business_id: str, receivable_id: str, for_update: bool = False) -> CustomerReceivable:
    stmt = (
        select(CustomerReceivable)
        .options(joinedload(CustomerReceivable.customer))
        .where(
            CustomerReceivable.id == receivable_id,
            CustomerReceivable.business_id == business_id,
        )
    )
    bind = db.get_bind()
    if for_update and bind is not None and bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    receivable = db.execute(stmt).scalars().first()
    if receivable is None:
        raise ReceivableServiceError("Créance introuvable.", status_code=404)
    return receivable


def list_receivables(
    db: Session, *, business_id: str, status: str | None = None, limit: int = 200
) -> list[CustomerReceivable]:
    stmt = (
        select(CustomerReceivable)
        .options(joinedload(CustomerReceivable.customer))
        .where(CustomerReceivable.business_id == business_id)
        .order_by(CustomerReceivable.created_at.desc())
        .limit(limit)
    )
    if status:
        stmt = stmt.where(CustomerReceivable.status == status)
    return list(db.execute(stmt).scalars().all())


def repay_receivable(
    db: Session,
    *,
    receivable: CustomerReceivable,
    payload: RepaymentCreate,
    idempotency_key: str,
    actor: User,
    request: Request | None = None,
) -> tuple[Transaction, CustomerReceivable, bool]:
    existing = db.execute(
        select(Transaction).where(
            Transaction.business_id == receivable.business_id,
            Transaction.idempotency_key == idempotency_key,
        )
    ).scalars().first()
    if existing is not None:
        if (
            existing.type != TransactionType.CUSTOMER_REPAYMENT
            or existing.related_receivable_id != receivable.id
            or existing.amount != payload.amount
        ):
            raise ReceivableServiceError(
                "Cette clé d'idempotence a déjà été utilisée pour une autre opération.",
                status_code=409,
            )
        return existing, receivable, False

    if receivable.status not in {"open", "partially_paid"} or receivable.outstanding_amount <= 0:
        raise ReceivableServiceError("Cette créance est déjà soldée.", status_code=409)
    if payload.amount > receivable.outstanding_amount:
        raise ReceivableServiceError(
            f"Le remboursement dépasse la créance restante ({receivable.outstanding_amount} FCFA).",
            status_code=409,
        )

    method = PaymentMethod(payload.payment_method)
    account = get_or_create_default_account(
        db, business_id=receivable.business_id, payment_method=method, for_update=True
    )
    if account is None:
        raise ReceivableServiceError("Compte financier indisponible pour ce moyen de paiement.", status_code=409)

    occurred_at = as_utc(payload.occurred_at) or utcnow()
    try:
        with db.begin_nested():
            account.current_balance += payload.amount
            receivable.outstanding_amount -= payload.amount
            receivable.status = "settled" if receivable.outstanding_amount == 0 else "partially_paid"

            transaction = Transaction(
                business_id=receivable.business_id,
                account_id=account.id,
                counter_account_id=None,
                customer_id=receivable.customer_id,
                related_receivable_id=receivable.id,
                sale_id=receivable.sale_id,
                type=TransactionType.CUSTOMER_REPAYMENT,
                status=TransactionStatus.CONFIRMED,
                amount=payload.amount,
                currency=receivable.currency,
                payment_method=method,
                category="remboursement",
                description=payload.note or f"Remboursement créance {receivable.id}",
                occurred_at=occurred_at,
                idempotency_key=idempotency_key,
            )
            db.add(transaction)
            db.flush()

            record_audit(
                db,
                action="receivable.repayment",
                resource_type="customer_receivable",
                resource_id=receivable.id,
                business_id=receivable.business_id,
                actor=actor,
                request=request,
                metadata={
                    "transaction_id": transaction.id,
                    "sale_id": receivable.sale_id,
                    "account_id": account.id,
                    "amount": payload.amount,
                    "payment_method": method.value,
                    "remaining": receivable.outstanding_amount,
                },
            )
    except IntegrityError as exc:
        raise ReceivableServiceError(
            "Cette clé d'idempotence a déjà été utilisée pour une autre opération.",
            status_code=409,
        ) from exc

    return transaction, receivable, True
