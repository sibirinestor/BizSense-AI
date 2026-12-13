"""Corrections contrôlées d'opérations financières confirmées.

Une correction ne supprime jamais l'opération et ne change ni son type ni son
compte. Le montant, la catégorie et la description sont mis à jour, le solde du
compte est ajusté du delta, et l'avant/après est écrit dans l'audit.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json

from decimal import Decimal

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time_utils import as_utc
from app.models.catalog import Product
from app.models.enums import TransactionStatus, TransactionType
from app.models.finance import Transaction, TransactionCorrection as TransactionCorrectionRecord
from app.models.merchant import FinancialAccount, User
from app.models.stock import STOCK_MOVEMENT_IN, STOCK_MOVEMENT_OUT, StockMovement
from app.models.suppliers import Supplier
from app.schemas.transaction import (
    TransactionCancellation,
    TransactionCorrection,
    TransactionCreate,
    TransactionOperationDraft,
)
from app.services.audit_service import record_audit
from app.services.confirmation_service import RepaymentIntegrityError, apply_operation_to_accounts
from app.services.db_locking import lock_accounts, lock_instance
from app.services.financial_rules import validate_operations

_CANCELLABLE_TYPES = {
    TransactionType.EXPENSE,
    TransactionType.STOCK_PURCHASE,
    TransactionType.SUPPLIER_PAYMENT,
    TransactionType.PERSONAL_WITHDRAWAL,
    TransactionType.CASH_SALE,
    TransactionType.MOBILE_MONEY_SALE,
    TransactionType.INTERNAL_TRANSFER,
    TransactionType.OWNER_CONTRIBUTION,
}
_CORRECTABLE_TYPES = {
    TransactionType.EXPENSE,
    TransactionType.STOCK_PURCHASE,
    TransactionType.SUPPLIER_PAYMENT,
    TransactionType.PERSONAL_WITHDRAWAL,
    TransactionType.CASH_SALE,
    TransactionType.MOBILE_MONEY_SALE,
    TransactionType.INTERNAL_TRANSFER,
    TransactionType.OWNER_CONTRIBUTION,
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
    TransactionType.OWNER_CONTRIBUTION,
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


def _lock_transaction_row(db: Session, tx: Transaction) -> Transaction:
    """Verrouille la ligne transaction avant tout contrôle métier.

    Le rechargement ``FOR UPDATE`` (PostgreSQL) sérialise les corrections et
    annulations concurrentes d'une même opération. Les contrôles effectués
    ensuite portent donc sur l'état réellement verrouillé.
    """
    return lock_instance(db, tx)


def _lock_transaction_accounts(
    db: Session, *, tx: Transaction
) -> tuple[FinancialAccount, FinancialAccount | None]:
    """Verrouille les comptes impactés dans l'ordre canonique cash -> momo."""
    source_account = _account_or_error(
        db, business_id=tx.business_id, account_id=tx.account_id
    )
    target_account = None
    if TransactionType(tx.type) == TransactionType.INTERNAL_TRANSFER:
        target_account = _account_or_error(
            db, business_id=tx.business_id, account_id=tx.counter_account_id
        )
    lock_accounts(db, [source_account, target_account])
    return source_account, target_account


def _reverse_stock_purchase(db: Session, *, tx: Transaction) -> None:
    """Compense l'entrée de stock d'un achat annulé, ou refuse (409).

    Appelé dans le même sous-transaction que la reprise de trésorerie :
    tout refus y annule aussi la reprise (aucun stock fantôme, aucun
    remboursement cash sans sortie de stock).

    Le lien fiable est un mouvement IN pointant sur l'achat
    (``reference_id == tx.id``). Les achats confirmés via le bot créent
    leur mouvement avec ``reference_id=None`` : le retrouver par produit
    et proximité de date serait fragile, donc on refuse proprement plutôt
    que de deviner — le commerçant peut enregistrer une sortie motivée.
    """
    linked_ins = list(
        db.execute(
            select(StockMovement).where(
                StockMovement.business_id == tx.business_id,
                StockMovement.reference_id == tx.id,
                StockMovement.movement_type == STOCK_MOVEMENT_IN,
            )
        ).scalars().all()
    )
    if not linked_ins:
        raise TransactionServiceError(
            "Cet achat de stock ne peut pas être annulé ici : le mouvement "
            "d'entrée lié à cet achat est introuvable, donc la quantité à "
            "retirer du stock est inconnue. Enregistre plutôt une sortie "
            "de stock motivée pour ce produit, puis annule l'opération — "
            "ou contacte ton référent. Rien n'a été modifié.",
            status_code=409,
        )

    quantities: dict[str, Decimal] = {}
    for movement in linked_ins:
        quantities[movement.product_id] = quantities.get(
            movement.product_id, Decimal("0")
        ) + Decimal(str(movement.quantity or 0))

    for product_id in sorted(quantities):
        product = db.get(Product, product_id)
        if product is None or product.business_id != tx.business_id:
            raise TransactionServiceError(
                "Produit introuvable pour l'achat annulé : annulation refusée, rien n'a été modifié.",
                status_code=409,
            )
        product = lock_instance(db, product)
        already = db.execute(
            select(StockMovement).where(
                StockMovement.business_id == tx.business_id,
                StockMovement.reference_type == "purchase_cancel",
                StockMovement.reference_id == tx.id,
                StockMovement.product_id == product.id,
                StockMovement.movement_type == STOCK_MOVEMENT_OUT,
            )
        ).scalars().first()
        if already is not None:
            continue
        needed = quantities[product_id]
        available = Decimal(str(product.quantity or 0))
        if available < needed:
            raise TransactionServiceError(
                f"Stock insuffisant pour annuler cet achat : il resterait "
                f"moins de {product.name} que la quantité achetée "
                f"({available} {product.unit} disponible(s), {needed} à retirer). "
                "Vends d'abord le reste ou enregistre une sortie motivée — "
                "rien n'a été modifié.",
                status_code=409,
            )
        product.quantity = available - needed
        db.add(
            StockMovement(
                business_id=tx.business_id,
                product_id=product.id,
                movement_type=STOCK_MOVEMENT_OUT,
                quantity=needed,
                reason=f"Annulation achat de stock : {tx.description or tx.id}",
                reference_type="purchase_cancel",
                reference_id=tx.id,
                occurred_at=datetime.now(timezone.utc),
            )
        )
    db.flush()


def _existing_reversal_for(db: Session, tx: Transaction) -> Transaction | None:
    """Retourne l'écriture d'annulation liée, verrouillée si possible.

    L'appelant doit déjà détenir le verrou de ``tx`` : l'ordre de verrouillage
    reste ainsi ``transaction d'origine -> reversal`` pour toutes les
    opérations, ce qui évite les deadlocks.
    """
    stmt = select(Transaction).where(Transaction.reversal_of_id == tx.id)
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalars().first()


def cancel_transaction(
    db: Session,
    *,
    transaction: Transaction,
    payload: TransactionCancellation,
    actor: User,
    request: Request | None = None,
) -> Transaction:
    """Annule une opération confirmée par une écriture de reversal liée.

    L'opération d'origine reste confirmée et historisée. Une nouvelle transaction
    du même type, reliée par ``reversal_of_id``, inverse exactement ses effets.
    La contrainte d'unicité sur ``reversal_of_id`` garantit l'idempotence.
    """
    # Verrou d'abord : les contrôles ci-dessous portent sur l'état verrouillé.
    tx = _lock_transaction_row(db, transaction)
    if tx.status != TransactionStatus.CONFIRMED:
        raise TransactionServiceError(
            "Seule une opération confirmée peut être annulée.", status_code=409
        )
    if tx.reversal_of_id:
        raise TransactionServiceError(
            "Cette écriture est déjà une annulation.", status_code=409
        )
    tx_type = TransactionType(tx.type)
    if tx_type not in _CANCELLABLE_TYPES:
        raise TransactionServiceError(
            "Ce type d'opération ne peut pas être annulé directement. "
            "Utilisez le flux métier approprié (vente, remboursement ou clôture), "
            "ou contactez votre référent si l'opération est erronée.",
            status_code=409,
        )
    if tx.sale_id or tx.related_receivable_id:
        raise TransactionServiceError(
            "Cette opération est liée à une vente ou à une créance : "
            "elle ne peut pas être annulée isolément. Contactez votre référent — "
            "l'historique est conservé, aucune suppression n'est possible.",
            status_code=409,
        )

    existing = _existing_reversal_for(db, tx)
    if existing is not None:
        # Annulation déjà réalisée (rejeu ou course concurrente) : on renvoie
        # l'écriture existante au lieu de laisser l'index unique produire un 500.
        return existing

    source_account, target_account = _lock_transaction_accounts(db, tx=tx)

    amount = int(tx.amount)
    reason = payload.reason.strip()
    with db.begin_nested():
        if tx_type in _INFLOW_TYPES:
            source_account.current_balance -= amount
        elif tx_type in _OUTFLOW_TYPES:
            source_account.current_balance += amount
        elif tx_type == TransactionType.INTERNAL_TRANSFER:
            source_account.current_balance += amount
            target_account.current_balance -= amount

        reversal = Transaction(
            business_id=tx.business_id,
            account_id=tx.account_id,
            counter_account_id=tx.counter_account_id,
            customer_id=None,
            related_receivable_id=None,
            sale_id=None,
            type=tx_type,
            status=TransactionStatus.CONFIRMED,
            amount=amount,
            currency=tx.currency,
            payment_method=tx.payment_method,
            category=tx.category,
            description=f"Annulation : {reason}",
            occurred_at=datetime.now(timezone.utc),
            source_message_id=None,
            reversal_of_id=tx.id,
            idempotency_key=f"reversal:{tx.id}",
        )
        db.add(reversal)
        db.flush()

        if tx_type == TransactionType.STOCK_PURCHASE:
            # Même sous-transaction : si la compensation de stock est
            # refusée, la reprise cash ci-dessus est annulée avec elle.
            _reverse_stock_purchase(db, tx=tx)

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
                "reason": reason,
                "reversal_id": reversal.id,
                "original_status": TransactionStatus.CONFIRMED.value,
                "amount": amount,
                "account_id": source_account.id,
                "counter_account_id": target_account.id if target_account else None,
            },
        )
    return reversal


def correct_transaction(
    db: Session,
    *,
    transaction: Transaction,
    payload: TransactionCorrection,
    actor: User,
    request: Request | None = None,
) -> Transaction:
    # Verrou d'abord : montant d'origine et statut sont lus après sérialisation.
    tx = _lock_transaction_row(db, transaction)
    if tx.status != TransactionStatus.CONFIRMED:
        raise TransactionServiceError(
            "Seule une opération confirmée peut être corrigée.", status_code=409
        )
    if tx.reversal_of_id:
        raise TransactionServiceError(
            "Cette écriture est une annulation : elle ne peut pas être corrigée. "
            "Corrige l'opération d'origine ou enregistre une nouvelle opération.",
            status_code=409,
        )
    if _existing_reversal_for(db, tx) is not None:
        raise TransactionServiceError(
            "Cette opération a été annulée : elle ne peut plus être corrigée. "
            "Saisis une nouvelle opération si nécessaire.",
            status_code=409,
        )
    tx_type = TransactionType(tx.type)
    if tx_type not in _CORRECTABLE_TYPES:
        raise TransactionServiceError(
            "Ce type d'opération ne peut pas être corrigé directement. "
            "Utilisez le flux métier approprié (vente, remboursement ou clôture), "
            "ou contactez votre référent si l'opération est erronée.",
            status_code=409,
        )
    if tx.sale_id or tx.related_receivable_id:
        raise TransactionServiceError(
            "Cette opération est liée à une vente ou à une créance : "
            "elle ne peut pas être corrigée isolément. Contactez votre référent — "
            "l'historique est conservé, aucune suppression n'est possible.",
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

    source_account, target_account = _lock_transaction_accounts(db, tx=tx)

    delta = new_amount - before["amount"]
    with db.begin_nested():
        if tx_type in _INFLOW_TYPES:
            source_account.current_balance += delta
        elif tx_type in _OUTFLOW_TYPES:
            source_account.current_balance -= delta
        elif tx_type == TransactionType.INTERNAL_TRANSFER:
            source_account.current_balance -= delta
            target_account.current_balance += delta

        after = {
            "amount": new_amount,
            "category": new_category,
            "description": new_description,
        }
        tx.amount = new_amount
        tx.category = new_category
        tx.description = new_description
        db.add(tx)
        db.flush()

        db.add(
            TransactionCorrectionRecord(
                business_id=tx.business_id,
                transaction_id=tx.id,
                actor_user_id=actor.id,
                reason=payload.reason.strip(),
                before_json=json.dumps(before, ensure_ascii=False, default=str),
                after_json=json.dumps(after, ensure_ascii=False, default=str),
            )
        )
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


def _find_transaction_by_idempotency_key(
    db: Session, *, business_id: str, idempotency_key: str
) -> Transaction | None:
    return db.execute(
        select(Transaction).where(
            Transaction.business_id == business_id,
            Transaction.idempotency_key == idempotency_key,
        )
    ).scalars().first()


# RC1 : sur la voie manuelle, ``supplier_name`` n'est transmis au brouillon
# (donc au fournisseur lié) que pour ces types — ceux documentés sur le
# schéma. ``apply_operation_to_accounts`` créerait sinon un fournisseur dès
# que ``op.supplier_name`` est présent, quel que soit le type (son filtrage
# ne porte que sur le repli ``counterparty_name``) ; la confirmation bot,
# hors périmètre ici, garde son comportement inchangé.
_SUPPLIER_LINK_TYPES = frozenset(
    {
        TransactionType.STOCK_PURCHASE,
        TransactionType.SUPPLIER_PAYMENT,
    }
)


def _normalize_supplier_name(value: str | None) -> str:
    """Même normalisation que ``Supplier.normalized_name`` (confirmation_service)."""
    return " ".join((value or "").strip().lower().split())


def _effective_supplier_name(payload: TransactionCreate) -> str | None:
    """Nom de fournisseur réellement pris en compte pour cette création manuelle."""
    if payload.transaction_type not in _SUPPLIER_LINK_TYPES:
        return None
    return (payload.supplier_name or "").strip() or None


def _existing_supplier_name(db: Session, existing: Transaction) -> str:
    """Nom normalisé du fournisseur déjà lié à ``existing`` (``""`` si aucun)."""
    if not existing.supplier_id:
        return ""
    supplier = db.get(Supplier, existing.supplier_id)
    if supplier is None or supplier.business_id != existing.business_id:
        return ""
    return supplier.normalized_name or _normalize_supplier_name(supplier.name)


def _manual_payload_matches(
    db: Session, existing: Transaction, payload: TransactionCreate
) -> bool:
    # Comparaison historique (type / montant / devise) étendue au fournisseur
    # effectif : un rejeu avec la même clé mais un autre fournisseur (ou sans
    # fournisseur alors que l'écriture en a un) ne doit pas renvoyer
    # silencieusement l'écriture existante — le 409 existant s'applique.
    # Pour les types hors ``_SUPPLIER_LINK_TYPES``, le fournisseur effectif
    # vaut ``None`` des deux côtés, conformément au brouillon construit.
    return (
        existing.type == payload.transaction_type
        and existing.amount == payload.amount
        and existing.currency == payload.currency
        and _existing_supplier_name(db, existing)
        == _normalize_supplier_name(_effective_supplier_name(payload))
    )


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
    existing = _find_transaction_by_idempotency_key(
        db, business_id=business_id, idempotency_key=idempotency_key
    )
    if existing is not None:
        if not _manual_payload_matches(db, existing, payload):
            raise TransactionServiceError(
                "Cette clé d'idempotence a déjà été utilisée pour une autre opération.",
                status_code=409,
            )
        return existing, False

    occurred_at = as_utc(payload.occurred_at)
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
        # RC1 : ``TransactionCreate.supplier_name`` est exposé par le schéma ;
        # il transite par le brouillon (limité aux achats de stock et
        # paiements fournisseur, voir ``_effective_supplier_name``) pour que
        # ``apply_operation_to_accounts`` crée/relie le ``Supplier`` et que
        # la liaison ``tx.supplier_id`` ci-dessous s'applique.
        supplier_name=_effective_supplier_name(payload),
    )
    validation = validate_operations([draft])
    if not validation.ok:
        raise TransactionServiceError(
            _validation_message(validation.errors), status_code=422
        )

    try:
        with db.begin_nested():
            applied = apply_operation_to_accounts(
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
            if applied.supplier is not None:
                # Lot 4b (voie manuelle) : même patron REG-H5 ci-dessous —
                # liaison fournisseur posée après flush, même savepoint.
                tx.supplier_id = applied.supplier.id
                db.flush()
            # REG-H5 (voie manuelle) : lier le mouvement de stock de l'achat
            # à la transaction créée, sinon son annulation reste impossible.
            if applied.stock_movement is not None:
                applied.stock_movement.reference_id = tx.id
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
                    "supplier_id": tx.supplier_id,
                },
            )
    except RepaymentIntegrityError as exc:
        # FIN-REPAYMENT sur la voie manuelle : la clarification devient un
        # 409 guidé (jamais un 500), le savepoint a déjà tout annulé.
        raise TransactionServiceError(exc.merchant_message, status_code=409) from exc
    except IntegrityError as exc:
        # Course concurrente sur la même clé : l'autre requête a inséré l'écriture.
        # On relit après rollback pour renvoyer un rejeu cohérent plutôt qu'un 500/409.
        db.rollback()
        existing = _find_transaction_by_idempotency_key(
            db, business_id=business_id, idempotency_key=idempotency_key
        )
        if existing is None:
            raise
        if not _manual_payload_matches(db, existing, payload):
            raise TransactionServiceError(
                "Cette clé d'idempotence a déjà été utilisée pour une autre opération.",
                status_code=409,
            ) from exc
        return existing, False

    return tx, True
