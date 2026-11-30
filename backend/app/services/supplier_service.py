"""Fournisseurs et dettes fournisseurs.

Les paiements passent par le service financier commun (``create_manual_transaction``)
afin de conserver les invariants déjà validés : écriture atomique, solde de
compte mis à jour, audit, idempotence. Le solde de la dette est décrémenté dans
la même transaction SQL ; il ne peut donc pas diverger du paiement enregistré.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import PaymentMethod, TransactionType
from app.models.finance import Transaction
from app.models.merchant import User
from app.models.suppliers import Supplier, SupplierDebt, SupplierDebtPayment
from app.schemas.suppliers import (
    SupplierCreate,
    SupplierDebtCreate,
    SupplierDebtPaymentCreate,
    SupplierUpdate,
)
from app.schemas.transaction import TransactionCreate
from app.services.audit_service import record_audit
from app.services.db_locking import lock_instance
from app.services.transaction_service import (
    TransactionServiceError,
    create_manual_transaction,
)


class SupplierServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_name(name: str | None) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def create_supplier(
    db: Session,
    *,
    business_id: str,
    payload: SupplierCreate,
    actor: User,
    request=None,
) -> Supplier:
    normalized = normalize_name(payload.name)
    existing = db.execute(
        select(Supplier).where(
            Supplier.business_id == business_id, Supplier.normalized_name == normalized
        )
    ).scalars().first()
    if existing is not None:
        raise SupplierServiceError("Un fournisseur porte déjà ce nom.", status_code=409)
    supplier = Supplier(
        business_id=business_id,
        name=payload.name,
        normalized_name=normalized,
        phone_number=(payload.phone_number or "").strip() or None,
        notes=(payload.notes or "").strip() or None,
    )
    db.add(supplier)
    db.flush()
    record_audit(
        db,
        action="supplier.create",
        resource_type="supplier",
        resource_id=supplier.id,
        business_id=business_id,
        actor=actor,
        request=request,
        metadata={"name": supplier.name},
    )
    return supplier


def update_supplier(
    db: Session,
    *,
    supplier: Supplier,
    payload: SupplierUpdate,
    actor: User,
    request=None,
) -> Supplier:
    changes: dict[str, object] = {}
    if payload.name is not None and payload.name != supplier.name:
        normalized = normalize_name(payload.name)
        clash = db.execute(
            select(Supplier).where(
                Supplier.business_id == supplier.business_id,
                Supplier.normalized_name == normalized,
                Supplier.id != supplier.id,
            )
        ).scalars().first()
        if clash is not None:
            raise SupplierServiceError("Un fournisseur porte déjà ce nom.", status_code=409)
        supplier.name = payload.name
        supplier.normalized_name = normalized
        changes["name"] = payload.name
    if "phone_number" in payload.model_fields_set:
        supplier.phone_number = (payload.phone_number or "").strip() or None
        changes["phone_number"] = bool(supplier.phone_number)
    if "notes" in payload.model_fields_set:
        supplier.notes = (payload.notes or "").strip() or None
        changes["notes"] = bool(supplier.notes)
    if payload.is_active is not None:
        supplier.is_active = payload.is_active
        changes["is_active"] = payload.is_active
    db.flush()
    record_audit(
        db,
        action="supplier.update",
        resource_type="supplier",
        resource_id=supplier.id,
        business_id=supplier.business_id,
        actor=actor,
        request=request,
        metadata={"changed_fields": sorted(changes)},
    )
    return supplier


def list_suppliers(db: Session, *, business_id: str, include_inactive: bool = True) -> list[Supplier]:
    stmt = (
        select(Supplier)
        .where(Supplier.business_id == business_id)
        .order_by(Supplier.name.asc())
    )
    if not include_inactive:
        stmt = stmt.where(Supplier.is_active.is_(True))
    return list(db.execute(stmt).scalars().all())


def supplier_outstanding_totals(db: Session, *, business_id: str) -> dict[str, int]:
    rows = db.execute(
        select(SupplierDebt.supplier_id, func.coalesce(func.sum(SupplierDebt.outstanding_amount), 0))
        .where(
            SupplierDebt.business_id == business_id,
            SupplierDebt.outstanding_amount > 0,
        )
        .group_by(SupplierDebt.supplier_id)
    ).all()
    return {supplier_id: int(total or 0) for supplier_id, total in rows}


def create_debt(
    db: Session,
    *,
    business_id: str,
    payload: SupplierDebtCreate,
    actor: User,
    request=None,
) -> SupplierDebt:
    supplier = db.get(Supplier, payload.supplier_id)
    if supplier is None or supplier.business_id != business_id:
        raise SupplierServiceError("Fournisseur introuvable.", status_code=404)
    if not supplier.is_active:
        raise SupplierServiceError("Ce fournisseur est désactivé.", status_code=409)
    debt = SupplierDebt(
        business_id=business_id,
        supplier_id=supplier.id,
        description=(payload.description or "").strip() or None,
        original_amount=payload.original_amount,
        outstanding_amount=payload.original_amount,
        currency="XOF",
        due_date=payload.due_date,
        status="open",
    )
    db.add(debt)
    db.flush()
    record_audit(
        db,
        action="supplier_debt.create",
        resource_type="supplier_debt",
        resource_id=debt.id,
        business_id=business_id,
        actor=actor,
        request=request,
        metadata={"supplier_id": supplier.id, "amount": debt.original_amount},
    )
    return debt


def list_debts(
    db: Session, *, business_id: str, status_filter: str | None = None
) -> list[SupplierDebt]:
    stmt = (
        select(SupplierDebt)
        .where(SupplierDebt.business_id == business_id)
        .order_by(SupplierDebt.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(SupplierDebt.status == status_filter)
    return list(db.execute(stmt).scalars().all())


def get_debt(db: Session, *, business_id: str, debt_id: str) -> SupplierDebt:
    debt = db.get(SupplierDebt, debt_id)
    if debt is None or debt.business_id != business_id:
        raise SupplierServiceError("Dette fournisseur introuvable.", status_code=404)
    return debt


def list_debt_payments(db: Session, *, debt_id: str) -> list[SupplierDebtPayment]:
    return list(
        db.execute(
            select(SupplierDebtPayment)
            .where(SupplierDebtPayment.supplier_debt_id == debt_id)
            .order_by(SupplierDebtPayment.occurred_at.asc())
        ).scalars().all()
    )


def record_debt_payment(
    db: Session,
    *,
    business_id: str,
    debt: SupplierDebt,
    payload: SupplierDebtPaymentCreate,
    idempotency_key: str,
    actor: User,
    request=None,
) -> tuple[SupplierDebtPayment, SupplierDebt, bool]:
    """Paie une dette fournisseur et écrit le mouvement de trésorerie.

    Retourne ``(paiement, dette, créé)``. Un rejeu avec la même clé renvoie le
    paiement existant sans modifier ni le solde de caisse ni le reste dû.
    """
    existing_tx = db.execute(
        select(Transaction).where(
            Transaction.business_id == business_id,
            Transaction.idempotency_key == idempotency_key,
        )
    ).scalars().first()
    if existing_tx is not None:
        payment = db.execute(
            select(SupplierDebtPayment).where(
                SupplierDebtPayment.transaction_id == existing_tx.id
            )
        ).scalars().first()
        if payment is None or payment.supplier_debt_id != debt.id or payment.amount != payload.amount:
            raise SupplierServiceError(
                "Cette clé d'idempotence a déjà été utilisée pour un autre paiement.",
                status_code=409,
            )
        return payment, debt, False

    debt = lock_instance(db, debt)
    if payload.amount > debt.outstanding_amount:
        raise SupplierServiceError(
            "Le paiement dépasse le reste dû "
            f"({debt.outstanding_amount} FCFA).",
            status_code=422,
        )

    supplier = db.get(Supplier, debt.supplier_id)
    supplier_name = supplier.name if supplier is not None else "fournisseur"
    description = f"Paiement dette fournisseur — {supplier_name}"
    if payload.note:
        description = f"{description} ({payload.note.strip()})"

    tx_payload = TransactionCreate(
        transaction_type=TransactionType.SUPPLIER_PAYMENT,
        amount=payload.amount,
        currency="XOF",
        payment_method=(
            PaymentMethod.CASH if payload.payment_method == "cash" else PaymentMethod.MOBILE_MONEY
        ),
        category="fournisseur",
        description=description[:500],
        occurred_at=payload.occurred_at,
    )
    try:
        transaction, _created_tx = create_manual_transaction(
            db,
            business_id=business_id,
            payload=tx_payload,
            idempotency_key=idempotency_key,
            actor=actor,
            request=request,
        )
    except TransactionServiceError as exc:
        raise SupplierServiceError(exc.message, status_code=exc.status_code) from exc

    payment = SupplierDebtPayment(
        business_id=business_id,
        supplier_debt_id=debt.id,
        transaction_id=transaction.id,
        amount=payload.amount,
        payment_method=payload.payment_method,
        occurred_at=payload.occurred_at or utcnow(),
    )
    db.add(payment)
    debt.outstanding_amount -= payload.amount
    debt.status = "settled" if debt.outstanding_amount == 0 else "partially_paid"
    db.flush()
    record_audit(
        db,
        action="supplier_debt.payment",
        resource_type="supplier_debt",
        resource_id=debt.id,
        business_id=business_id,
        actor=actor,
        request=request,
        metadata={
            "amount": payment.amount,
            "transaction_id": transaction.id,
            "outstanding_after": debt.outstanding_amount,
        },
    )
    return payment, debt, True


def debt_outstanding_total(db: Session, *, business_id: str) -> int:
    total = db.execute(
        select(func.coalesce(func.sum(SupplierDebt.outstanding_amount), 0)).where(
            SupplierDebt.business_id == business_id
        )
    ).scalar_one()
    return int(total or 0)
