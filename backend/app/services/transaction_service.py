"""Corrections contrôlées d'opérations financières confirmées.

Une correction ne supprime jamais l'opération et ne change ni son type ni son
compte. Le montant, la catégorie et la description sont mis à jour, le solde du
compte est ajusté du delta, et l'avant/après est écrit dans l'audit.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount, User
from app.schemas.transaction import (
    TransactionCancellation,
    TransactionCorrection,
    TransactionCreate,
    TransactionOperationDraft,
)
from app.services.audit_service import record_audit
from app.services.confirmation_service import _apply_operation_to_accounts
from app.services.financial_rules import validate_operations

_CANCELLABLE_TYPES = {
    TransactionType.EXPENSE,
    TransactionType.STOCK_PURCHASE,
    TransactionType.SUPPLIER_PAYMENT,
    TransactionType.PERSONAL_WITHDRAWAL,
    TransactionType.CASH_SALE,
    TransactionType.MOBILE_MONEY_SALE,
    TransactionType.INTERNAL_TRANSFER,
}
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


def cancel_transaction(
    db: Session,
    *,
    transaction: Transaction,
    payload: TransactionCancellation,
    actor: User,
    request: Request | None = None,
) -> Transaction:
    """Annule une opération confirmée sans la supprimer.

    L'opération garde sa trace (statut ``cancelled``), ses effets sur les comptes
    sont inversés et l'audit conserve motif, avant/après et l'auteur. Une
    opération liée à une vente, une créance ou un remboursement doit être
    annulée via son flux métier pour préserver la cohérence de la dette.
    """
    tx = transaction
    if tx.status != TransactionStatus.CONFIRMED:
        raise TransactionServiceError(
            "Seule une opération confirmée peut être annulée.", status_code=409
        )
    tx_type = TransactionType(tx.type)
    if tx_type not in _CANCELLABLE_TYPES:
        raise TransactionServiceError(
            "Ce type d'opération ne peut pas être annulé directement. "
            "Utilisez le flux métier approprié (vente, remboursement ou clôture).",
            status_code=409,
        )
    if tx.sale_id or tx.related_receivable_id:
        raise TransactionServiceError(
            "Cette opération est liée à une vente ou à une créance : "
            "annulez la vente ou le remboursement, pas l'écriture isolée.",
            status_code=409,
        )

    source_account = _account_or_error(
        db, business_id=tx.business_id, account_id=tx.account_id
    )
    target_account = None
    if tx_type == TransactionType.INTERNAL_TRANSFER:
        target_account = _account_or_error(
            db, business_id=tx.business_id, account_id=tx.counter_account_id
        )

    amount = int(tx.amount)
    with db.begin_nested():
        if tx_type in _INFLOW_TYPES:
            source_account.current_balance -= amount
        elif tx_type in _OUTFLOW_TYPES:
            source_account.current_balance += amount
        elif tx_type == TransactionType.INTERNAL_TRANSFER:
            source_account.current_balance += amount
            target_account.current_balance -= amount

        tx.status = TransactionStatus.CANCELLED
        db.add(tx)
        db.flush()

        record_audit(
            db,
            action="transaction.cancel",
            resource_type="transaction",
            resource_id=tx.id,
            business_id=tx.business_id,
            actor=actor,
            request=request,
            status="success",
            metadata={
                "reason": payload.reason.strip(),
                "before": {"status": TransactionStatus.CONFIRMED.value, "amount": amount},
                "after": {"status": TransactionStatus.CANCELLED.value},
                "account_id": source_account.id,
                "counter_account_id": target_account.id if target_account else None,
            },
        )
    return tx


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


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


_VALIDATION_MESSAGES = {
    "amount_must_be_positive": "Le montant doit être strictement positif.",
    "unsupported_currency": "Seule la devise XOF est prise en charge.",
    "payment_method_required": "Le moyen de paiement est obligatoire pour ce type d'opération.",
    "sale_type_payment_mismatch": "Le type de vente ne correspond pas au moyen de paiement.",
    "transfer_direction_required": (
        "Indiquez le compte source et le compte destination du transfert "
        "(cash ou mobile_money)."
    ),
    "needs_clarification": "Cette opération nécessite une clarification.",
}


def _validation_message(errors: list[str]) -> str:
    messages: list[str] = []
    for error in errors:
        code = error.split(":", 1)[-1]
        message = _VALIDATION_MESSAGES.get(code)
        if message and message not in messages:
            messages.append(message)
    if messages:
        return " ".join(messages)
    return "Opération invalide : " + ", ".join(errors)


def create_manual_transaction(
    db: Session,
    *,
    business_id: str,
    payload: TransactionCreate,
    idempotency_key: str,
    actor: User,
    request: Request | None = None,
) -> tuple[Transaction, bool]:
    """Crée une opération confirmée, son mouvement de compte et sa trace d'audit.

    Retourne ``(transaction, created)``. Un rejeu avec la même clé d'idempotence
    et la même opération renvoie l'écriture existante sans toucher aux soldes ;
    une clé réutilisée pour une autre opération est refusée.
    """
    existing = db.execute(
        select(Transaction).where(
            Transaction.business_id == business_id,
            Transaction.idempotency_key == idempotency_key,
        )
    ).scalars().first()
    if existing is not None:
        if (
            existing.type != payload.transaction_type
            or existing.amount != payload.amount
            or existing.currency != payload.currency
        ):
            raise TransactionServiceError(
                "Cette clé d'idempotence a déjà été utilisée pour une autre opération.",
                status_code=409,
            )
        return existing, False

    occurred_at = _as_utc(payload.occurred_at)
    if occurred_at is None:
        occurred_at = datetime.now(timezone.utc)

    draft = TransactionOperationDraft(
        operation_index=1,
        transaction_type=payload.transaction_type,
        amount=payload.amount,
        currency=payload.currency,
        category=(payload.category or "").strip()[:120] or None,
        payment_method=payload.payment_method,
        description=(payload.description or "").strip()[:500] or None,
        occurred_at=occurred_at,
        source_account=(payload.source_account or "").strip() or None,
        destination_account=(payload.destination_account or "").strip() or None,
    )
    validation = validate_operations([draft])
    if not validation.ok:
        raise TransactionServiceError(
            _validation_message(validation.errors), status_code=422
        )

    try:
        with db.begin_nested():
            applied = _apply_operation_to_accounts(
                db, business_id=business_id, op=draft
            )
            tx = Transaction(
                business_id=business_id,
                account_id=applied.account.id if applied.account else None,
                counter_account_id=(
                    applied.counter_account.id if applied.counter_account else None
                ),
                customer_id=None,
                related_receivable_id=None,
                sale_id=None,
                type=payload.transaction_type,
                status=TransactionStatus.CONFIRMED,
                amount=payload.amount,
                currency=payload.currency,
                payment_method=payload.payment_method,
                category=draft.category,
                description=draft.description,
                occurred_at=occurred_at,
                source_message_id=None,
                idempotency_key=idempotency_key,
            )
            db.add(tx)
            db.flush()

            record_audit(
                db,
                action="transaction.create",
                resource_type="transaction",
                resource_id=tx.id,
                business_id=business_id,
                actor=actor,
                request=request,
                metadata={
                    "type": payload.transaction_type.value,
                    "amount": payload.amount,
                    "currency": payload.currency,
                    "payment_method": payload.payment_method.value,
                    "account_id": tx.account_id,
                    "counter_account_id": tx.counter_account_id,
                },
            )
    except IntegrityError as exc:
        raise TransactionServiceError(
            "Cette clé d'idempotence a déjà été utilisée pour une autre opération.",
            status_code=409,
        ) from exc

    return tx, True
