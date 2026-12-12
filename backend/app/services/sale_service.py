from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalog import Product
from app.models.enums import PaymentMethod, SaleStatus, TransactionStatus, TransactionType
from app.models.finance import Customer, Transaction
from app.models.merchant import FinancialAccount
from app.models.sales import Sale, SaleLine
from app.schemas.sale import SaleCreate, SaleLineCreate, SaleUpdate
from app.schemas.transaction import TransactionOperationDraft
from app.services.confirmation_service import apply_operation_to_accounts
from app.services.financial_rules import validate_operations
from app.services.db_locking import lock_instance
from app.services.stock_service import StockServiceError, deduct_sale_stock, validate_sale_stock


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class SaleServiceResult:
    ok: bool
    sale: Sale | None = None
    error: str | None = None
    transactions: list[Transaction] = field(default_factory=list)
    conflict: bool = False


def _money_from_decimal(value: Decimal) -> int:
    # Explicit rounding rule for FCFA integer amounts.
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_line_total(quantity: Decimal, unit_price: int) -> int:
    return _money_from_decimal((Decimal(quantity) * Decimal(unit_price)))


def _generate_sale_number() -> str:
    now = datetime.now(timezone.utc)
    return f"SALE-{now.strftime('%Y%m%d')}-{uuid4().hex[:8].upper()}"


def _resolve_customer(db: Session, *, business_id: str, customer_id: str) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None or customer.business_id != business_id:
        raise ValueError("Customer not found")
    return customer


def _build_line(db: Session, *, business_id: str, line_in: SaleLineCreate) -> SaleLine:
    if line_in.quantity <= 0:
        raise ValueError("Invalid quantity")
    if line_in.unit_price is not None and line_in.unit_price < 0:
        raise ValueError("Negative price not allowed")

    product: Product | None = None
    if line_in.product_id:
        product = db.get(Product, line_in.product_id)
        if product is None or product.business_id != business_id:
            raise ValueError("Product not found")
        if not product.is_active:
            raise ValueError("Inactive product cannot be sold")

    description = (line_in.description or (product.name if product else "")).strip()
    if not description:
        raise ValueError("Line description is required")

    unit = (line_in.unit or (product.unit if product else "pièce")).strip() or "pièce"
    unit_price = line_in.unit_price if line_in.unit_price is not None else (product.sale_price if product and product.sale_price is not None else None)
    if unit_price is None:
        raise ValueError(f"Unit price required for {description}")
    if unit_price < 0:
        raise ValueError("Negative price not allowed")

    line_total = compute_line_total(line_in.quantity, unit_price)
    if line_total < 0:
        raise ValueError("Invalid line total")

    return SaleLine(
        business_id=business_id,
        product_id=product.id if product else None,
        description=description,
        quantity=Decimal(line_in.quantity),
        unit=unit,
        unit_price=unit_price,
        line_total=line_total,
        cost_price_snapshot=product.purchase_price if product else None,
    )


def recompute_totals(sale: Sale) -> None:
    subtotal = sum(line.line_total for line in sale.lines)
    if sale.discount_total < 0:
        raise ValueError("Discount cannot be negative")
    if sale.discount_total > subtotal:
        raise ValueError("Discount cannot exceed subtotal")
    total = subtotal - sale.discount_total
    if sale.amount_paid < 0:
        raise ValueError("Amount paid cannot be negative")
    if sale.amount_paid > total:
        raise ValueError("Amount paid cannot exceed total")
    sale.subtotal = subtotal
    sale.total_amount = total
    sale.amount_due = total - sale.amount_paid


def create_sale(db: Session, *, business_id: str, payload: SaleCreate) -> SaleServiceResult:
    if not payload.lines:
        return SaleServiceResult(ok=False, error="Sale must have at least one line")
    if payload.currency.upper() != "XOF":
        return SaleServiceResult(ok=False, error="Only XOF currency is supported in MVP")

    customer: Customer | None = None
    if payload.customer_id:
        try:
            customer = _resolve_customer(db, business_id=business_id, customer_id=payload.customer_id)
        except ValueError as e:
            return SaleServiceResult(ok=False, error=str(e))

    try:
        lines = [_build_line(db, business_id=business_id, line_in=line_in) for line_in in payload.lines]
    except ValueError as e:
        return SaleServiceResult(ok=False, error=str(e))

    if payload.amount_paid > 0 and payload.payment_method is None:
        return SaleServiceResult(ok=False, error="Payment method is required when amount_paid > 0")
    if payload.amount_paid == 0 and payload.payment_method is not None:
        # allow but not necessary; ignore
        pass

    sale = Sale(
        business_id=business_id,
        customer_id=customer.id if customer else None,
        sale_number=_generate_sale_number(),
        status=SaleStatus.PENDING_CONFIRMATION,
        sale_date=payload.sale_date or utcnow(),
        due_date=payload.due_date,
        subtotal=0,
        discount_total=payload.discount_total,
        total_amount=0,
        amount_paid=payload.amount_paid,
        amount_due=0,
        currency=payload.currency.upper(),
        payment_method=payload.payment_method,
        notes=payload.notes,
        source_channel=payload.source_channel or "api",
    )
    sale.lines = lines
    try:
        recompute_totals(sale)
    except ValueError as e:
        return SaleServiceResult(ok=False, error=str(e))

    # Credit sale requires customer
    if sale.amount_due > 0 and sale.customer_id is None:
        return SaleServiceResult(ok=False, error="Customer is required for credit or partially paid sale")

    db.add(sale)
    db.flush()
    return SaleServiceResult(ok=True, sale=sale)


def update_pending_sale(db: Session, *, sale: Sale, payload: SaleUpdate) -> SaleServiceResult:
    if sale.status != SaleStatus.PENDING_CONFIRMATION:
        return SaleServiceResult(
            ok=False,
            sale=sale,
            error=(
                "Cette vente est déjà confirmée : elle ne peut plus être modifiée ici. "
                "Pour corriger une erreur, contactez votre référent — l'historique est conservé."
            ),
            conflict=True,
        )

    if "customer_id" in payload.model_fields_set:
        if payload.customer_id is None:
            sale.customer_id = None
        else:
            try:
                customer = _resolve_customer(db, business_id=sale.business_id, customer_id=payload.customer_id)
            except ValueError as e:
                return SaleServiceResult(ok=False, sale=sale, error=str(e))
            sale.customer_id = customer.id

    if payload.sale_date is not None:
        sale.sale_date = payload.sale_date
    if "due_date" in payload.model_fields_set:
        sale.due_date = payload.due_date
    if payload.notes is not None:
        sale.notes = payload.notes
    if payload.discount_total is not None:
        sale.discount_total = payload.discount_total
    if payload.amount_paid is not None:
        sale.amount_paid = payload.amount_paid
    if payload.payment_method is not None:
        sale.payment_method = payload.payment_method

    if payload.lines is not None:
        if len(payload.lines) < 1:
            return SaleServiceResult(ok=False, sale=sale, error="Sale must have at least one line")
        # replace lines
        for old in list(sale.lines):
            db.delete(old)
        db.flush()
        try:
            new_lines = [_build_line(db, business_id=sale.business_id, line_in=line_in) for line_in in payload.lines]
        except ValueError as e:
            return SaleServiceResult(ok=False, sale=sale, error=str(e))
        for l in new_lines:
            l.sale_id = sale.id
        sale.lines = new_lines
        db.flush()

    try:
        recompute_totals(sale)
    except ValueError as e:
        return SaleServiceResult(ok=False, sale=sale, error=str(e))

    if sale.amount_due > 0 and sale.customer_id is None:
        return SaleServiceResult(ok=False, sale=sale, error="Customer is required for credit or partially paid sale")
    if sale.amount_paid > 0 and sale.payment_method not in {"cash", "mobile_money"}:
        return SaleServiceResult(ok=False, sale=sale, error="Payment method is required when amount_paid > 0")

    db.flush()
    return SaleServiceResult(ok=True, sale=sale)


def _create_sale_transaction(
    db: Session,
    *,
    sale: Sale,
    tx_type: TransactionType,
    amount: int,
    payment_method: PaymentMethod,
    account: FinancialAccount | None,
    customer: Customer | None,
    related_receivable_id: str | None,
    idempotency_key: str,
    description: str,
) -> Transaction:
    tx = Transaction(
        business_id=sale.business_id,
        account_id=account.id if account else None,
        counter_account_id=None,
        customer_id=customer.id if customer else None,
        related_receivable_id=related_receivable_id,
        sale_id=sale.id,
        type=tx_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency=sale.currency,
        payment_method=payment_method,
        category="vente",
        description=description,
        occurred_at=sale.sale_date,
        source_message_id=sale.source_message_id,
        idempotency_key=idempotency_key,
    )
    db.add(tx)
    db.flush()
    return tx


def _build_operations(sale: Sale, *, payment_method: str | None, customer: Customer | None) -> list[TransactionOperationDraft]:
    operations: list[TransactionOperationDraft] = []
    index = 1
    if sale.amount_paid > 0:
        operations.append(
            TransactionOperationDraft(
                operation_index=index,
                transaction_type=(
                    TransactionType.CASH_SALE
                    if payment_method == "cash"
                    else TransactionType.MOBILE_MONEY_SALE
                ),
                amount=sale.amount_paid,
                currency=sale.currency,
                payment_method=(
                    PaymentMethod.CASH if payment_method == "cash" else PaymentMethod.MOBILE_MONEY
                ),
                occurred_at=sale.sale_date,
                description=f"Vente {sale.sale_number} - encaissement",
                customer_name=customer.name if customer else None,
            )
        )
        index += 1
    if sale.amount_due > 0:
        operations.append(
            TransactionOperationDraft(
                operation_index=index,
                transaction_type=TransactionType.CREDIT_SALE,
                amount=sale.amount_due,
                currency=sale.currency,
                occurred_at=sale.sale_date,
                description=f"Vente {sale.sale_number} - crédit",
                customer_name=customer.name if customer else None,
            )
        )
    return operations


def confirm_sale(db: Session, *, sale: Sale, payment_method: str | None = None) -> SaleServiceResult:
    # Verrou de ligne sur la vente (ordre global : vente -> comptes ->
    # créance -> produits) : deux confirmations concurrentes sont sérialisées
    # et la seconde relit le statut frais après acquisition du verrou.
    lock_instance(db, sale)
    if sale.status == SaleStatus.CONFIRMED:
        existing = db.execute(select(Transaction).where(Transaction.sale_id == sale.id)).scalars().all()
        return SaleServiceResult(
            ok=False,
            sale=sale,
            error=(
                "Cette vente est déjà confirmée : elle ne peut pas être confirmée une "
                "seconde fois. Si un montant est erroné, contactez votre référent."
            ),
            transactions=list(existing),
            conflict=True,
        )
    if sale.status != SaleStatus.PENDING_CONFIRMATION:
        return SaleServiceResult(ok=False, sale=sale, error="Sale cannot be confirmed")

    # Validate document
    if not sale.lines:
        return SaleServiceResult(ok=False, sale=sale, error="Sale must have at least one line")
    try:
        recompute_totals(sale)
    except ValueError as e:
        return SaleServiceResult(ok=False, sale=sale, error=str(e))
    if sale.total_amount <= 0:
        return SaleServiceResult(ok=False, sale=sale, error="Sale total must be positive")
    if sale.amount_due > 0 and sale.customer_id is None:
        return SaleServiceResult(ok=False, sale=sale, error="Customer is required for credit or partially paid sale")

    effective_pm = payment_method or sale.payment_method
    if sale.amount_paid > 0 and effective_pm not in {"cash", "mobile_money"}:
        return SaleServiceResult(ok=False, sale=sale, error="Payment method is required when amount_paid > 0")
    if effective_pm in {"cash", "mobile_money"}:
        sale.payment_method = effective_pm

    customer = db.get(Customer, sale.customer_id) if sale.customer_id else None
    if sale.customer_id and (customer is None or customer.business_id != sale.business_id):
        return SaleServiceResult(ok=False, sale=sale, error="Customer not found")

    stock_error = validate_sale_stock(db, sale=sale)
    if stock_error:
        return SaleServiceResult(ok=False, sale=sale, error=stock_error)

    operations = _build_operations(sale, payment_method=effective_pm, customer=customer)
    validation = validate_operations(operations)
    if not validation.ok:
        return SaleServiceResult(ok=False, sale=sale, error="Invalid financial operation: " + ", ".join(validation.errors))

    created: list[Transaction] = []
    # A sale confirmation is one atomic unit: a paid inflow and its remaining
    # receivable can never be half-recorded. Tracked stock leaves in the same
    # nested transaction, so a stock failure rolls back every financial write.
    try:
        with db.begin_nested():
            for op in operations:
                idempotency_key = f"sale:{sale.id}:{'paid' if op.transaction_type != TransactionType.CREDIT_SALE else 'credit'}"
                existing_tx = db.execute(
                    select(Transaction).where(
                        Transaction.business_id == sale.business_id,
                        Transaction.idempotency_key == idempotency_key,
                    )
                ).scalars().first()
                if existing_tx:
                    created.append(existing_tx)
                    continue

                applied = apply_operation_to_accounts(db, business_id=sale.business_id, op=op)
                if applied.receivable is not None and op.transaction_type == TransactionType.CREDIT_SALE:
                    applied.receivable.sale_id = sale.id
                    applied.receivable.due_date = sale.due_date
                created.append(
                    _create_sale_transaction(
                        db,
                        sale=sale,
                        tx_type=op.transaction_type,
                        amount=op.amount,
                        payment_method=op.payment_method,
                        account=applied.account,
                        customer=applied.customer or customer,
                        related_receivable_id=applied.receivable.id if applied.receivable else None,
                        idempotency_key=idempotency_key,
                        description=op.description,
                    )
                )

            deduct_sale_stock(db, sale=sale)
            sale.status = SaleStatus.CONFIRMED
            db.flush()
    except StockServiceError as exc:
        return SaleServiceResult(ok=False, sale=sale, error=str(exc))
    return SaleServiceResult(ok=True, sale=sale, transactions=created)


def cancel_sale(db: Session, *, sale: Sale) -> SaleServiceResult:
    if sale.status == SaleStatus.CONFIRMED:
        return SaleServiceResult(
            ok=False,
            sale=sale,
            error=(
                "Cette vente est déjà confirmée : elle ne peut pas être annulée ici. "
                "Le brouillon en attente peut être annulé avant confirmation ; pour une "
                "vente confirmée, contactez votre référent — aucune suppression n'est possible."
            ),
            conflict=True,
        )
    if sale.status == SaleStatus.CANCELLED:
        return SaleServiceResult(ok=True, sale=sale)
    sale.status = SaleStatus.CANCELLED
    db.flush()
    return SaleServiceResult(ok=True, sale=sale)
