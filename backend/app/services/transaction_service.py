"""Corrections contrôlées d'opérations financières confirmées.

Une correction ne supprime jamais l'opération et ne change ni son type ni son
compte. Le montant, la catégorie et la description sont mis à jour, le solde du
compte est ajusté du delta, et l'avant/après est écrit dans l'audit.
"""

from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.enums import TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount, User
from app.schemas.transaction import TransactionCorrection
from app.services.audit_service import record_audit

_CORRECTABLE_TYPES = {
    TransactionType.EXPENSE,
    TransactionType.STOCK_PURCHASE,
    TransactionType.SUPPLIER_PAYMENT,
    TransactionType.PERSONAL_WITHDRAWAL,
    TransactionType.CASH_SALE,
    TransactionType.MOBILE_MONEY_SALE,
    TransactionType.INTERNAL_TRANSFER,
}
_OUTFLOW_TYPES = {
    TransactionType.EXPENSE,
    TransactionType.STOCK_PURCHASE,
    TransactionType.SUPPLIER_PAYMENT,
    TransactionType.PERSONAL_WITHDRAWAL,
}
_INFLOW_TYPES = {
    TransactionType.CASH_SALE,
    TransactionType.MOBILE_MONEY_SALE,
}


class TransactionServiceError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _account_or_error(db: Session, *, business_id: str, account_id: str | None) -> FinancialAccount:
    account = db.get(FinancialAccount, account_id) if account_id else None
    if account is None or account.business_id != business_id:
        raise TransactionServiceError(
            "Compte financier introuvable pour cette opération.", status_code=409
        )
    return account


def correct_transaction(
    db: Session,
    *,
    transaction: Transaction,
    payload: TransactionCorrection,
    actor: User,
    request: Request | None = None,
) -> Transaction:
    tx = transaction
    if tx.status != TransactionStatus.CONFIRMED:
        raise TransactionServiceError(
            "Seule une opération confirmée peut être corrigée.", status_code=409
        )
    tx_type = TransactionType(tx.type)
    if tx_type not in _CORRECTABLE_TYPES:
        raise TransactionServiceError(
            "Ce type d'opération ne peut pas être corrigé directement. "
            "Utilisez le flux métier approprié (vente, remboursement ou clôture).",
            status_code=409,
        )
    if tx.sale_id or tx.related_receivable_id:
        raise TransactionServiceError(
            "Cette opération est liée à une vente ou à une créance : "
            "corrigez la vente ou le remboursement, pas l'écriture isolée.",
            status_code=409,
        )

    before = {
        "amount": int(tx.amount),
        "category": tx.category,
        "description": tx.description,
    }
    new_amount = int(payload.amount) if payload.amount is not None else int(tx.amount)
    new_category = payload.category if "category" in payload.model_fields_set else tx.category
    new_description = (
        payload.description if "description" in payload.model_fields_set else tx.description
    )
    new_category = (new_category or "").strip()[:120] or None
    new_description = (new_description or "").strip()[:500] or None

    if (
        new_amount == before["amount"]
        and new_category == before["category"]
        and new_description == before["description"]
    ):
        raise TransactionServiceError("Aucune modification réelle à enregistrer.", status_code=400)

    source_account = _account_or_error(
        db, business_id=tx.business_id, account_id=tx.account_id
    )
    target_account = None
    if tx_type == TransactionType.INTERNAL_TRANSFER:
        target_account = _account_or_error(
            db, business_id=tx.business_id, account_id=tx.counter_account_id
        )

    delta = new_amount - before["amount"]
    with db.begin_nested():
        if tx_type in _INFLOW_TYPES:
            source_account.current_balance += delta
        elif tx_type in _OUTFLOW_TYPES:
            source_account.current_balance -= delta
        elif tx_type == TransactionType.INTERNAL_TRANSFER:
            source_account.current_balance -= delta
            target_account.current_balance += delta

        tx.amount = new_amount
        tx.category = new_category
        tx.description = new_description
        db.add(tx)
        db.flush()

        record_audit(
            db,
            action="transaction.correct",
            resource_type="transaction",
            resource_id=tx.id,
            business_id=tx.business_id,
            actor=actor,
            request=request,
            metadata={
                "reason": payload.reason.strip(),
                "before": before,
                "after": {
                    "amount": tx.amount,
                    "category": tx.category,
                    "description": tx.description,
                },
                "account_id": source_account.id,
                "counter_account_id": target_account.id if target_account else None,
            },
        )
    return tx
