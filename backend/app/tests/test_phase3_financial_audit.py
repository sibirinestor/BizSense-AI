"""Phase 3, Task 1: financial reliability audit tests.

These tests exercise the real services and database. They assert both the financial
behaviour of the 8 audited scenarios and the integrity invariants (idempotency,
cancellation, atomicity, validation, isolation, balance reconciliation).
"""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models.conversation import Conversation
from app.models.enums import PaymentMethod, PendingConfirmationStatus, TransactionType
from app.models.finance import Customer, CustomerReceivable, PendingConfirmation, Transaction
from app.models.merchant import Business, FinancialAccount, User
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import (
    apply_correction,
    cancel_pending,
    confirm_pending,
    create_pending_confirmation,
)
from app.services.financial_integrity import audit_business_balances
from app.services.financial_rules import validate_operations

from app.tests.test_phase2_integration import bootstrap, send

TZ = timezone.utc
NOW = datetime(2026, 5, 1, 12, 0, tzinfo=TZ)


def make_merchant(db, tag: str = "1"):
    user = User(phone_number=f"+2289300{tag}", display_name=f"Merchant {tag}")
    db.add(user)
    db.flush()
    business = Business(owner_user_id=user.id, name=f"Biz {tag}")
    db.add(business)
    db.flush()
    conversation = Conversation(
        business_id=business.id, channel="audit", channel_user_id=f"+2289300{tag}"
    )
    db.add(conversation)
    db.flush()
    db.commit()
    return business, conversation


def draft(index: int = 1, **kwargs) -> TransactionOperationDraft:
    base = dict(
        operation_index=index,
        transaction_type=TransactionType.CASH_SALE,
        amount=10000,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        occurred_at=NOW,
        description="audit",
    )
    base.update(kwargs)
    return TransactionOperationDraft(**base)


def make_pending(db, business, conversation, operations, now=NOW):
    payload = PendingConfirmationPayload(source_text="audit", operations=operations)
    pending = create_pending_confirmation(
        db, business_id=business.id, conversation_id=conversation.id, payload=payload, now=now
    )
    db.commit()
    return pending


def confirm(db, business, conversation, operations, now=NOW):
    pending = make_pending(db, business, conversation, operations, now=now)
    result = confirm_pending(db, pending=pending, now=now + timedelta(minutes=1))
    db.commit()
    assert result.ok is True, result.message
    return result, pending


def balances(db, business) -> dict[str, int]:
    db.expire_all()
    return {
        account.account_type: account.current_balance
        for account in db.query(FinancialAccount).filter_by(business_id=business.id).all()
    }


# ---------------------------------------------------------------------------
# 1. The 8 audited financial scenarios
# ---------------------------------------------------------------------------


def test_cash_sale_increases_sales_and_cash(db_session):
    business, conversation = make_merchant(db_session)
    result, _ = confirm(
        db_session, business, conversation, [draft(amount=25000, category="vente")]
    )

    assert result.transactions[0].type == TransactionType.CASH_SALE
    assert result.transactions[0].amount == 25000
    assert balances(db_session, business) == {"cash": 25000}

    audit = audit_business_balances(db_session, business.id)
    assert audit.recorded == {"cash": 25000}
    assert audit.theoretical == {"cash": 25000}
    assert audit.consistent is True


def test_mobile_money_sale_increases_sales_and_mobile_money(db_session):
    business, conversation = make_merchant(db_session)
    confirm(
        db_session,
        business,
        conversation,
        [
            draft(
                amount=15000,
                transaction_type=TransactionType.MOBILE_MONEY_SALE,
                payment_method=PaymentMethod.MOBILE_MONEY,
            )
        ],
    )

    assert balances(db_session, business) == {"mobile_money": 15000}
    assert audit_business_balances(db_session, business.id).consistent is True


def test_credit_sale_increases_receivable_without_treasury(db_session):
    business, conversation = make_merchant(db_session)
    result, _ = confirm(
        db_session,
        business,
        conversation,
        [
            draft(
                amount=10000,
                transaction_type=TransactionType.CREDIT_SALE,
                payment_method=PaymentMethod.UNKNOWN,
                customer_name="Kossi",
            )
        ],
    )

    assert result.transactions[0].related_receivable_id is not None
    assert balances(db_session, business) == {}
    receivable = db_session.query(CustomerReceivable).filter_by(business_id=business.id).one()
    assert receivable.original_amount == 10000
    assert receivable.outstanding_amount == 10000
    assert receivable.status == "open"
    assert audit_business_balances(db_session, business.id).consistent is True


def test_repayment_reduces_receivable_and_cash_without_new_sale(db_session):
    business, conversation = make_merchant(db_session)
    confirm(
        db_session,
        business,
        conversation,
        [
            draft(
                amount=10000,
                transaction_type=TransactionType.CREDIT_SALE,
                payment_method=PaymentMethod.UNKNOWN,
                customer_name="Kossi",
            )
        ],
    )
    confirm(
        db_session,
        business,
        conversation,
        [
            draft(
                amount=4000,
                transaction_type=TransactionType.CUSTOMER_REPAYMENT,
                customer_name="Kossi",
            )
        ],
    )

    receivable = db_session.query(CustomerReceivable).filter_by(business_id=business.id).one()
    assert receivable.outstanding_amount == 6000
    assert receivable.status == "partially_paid"
    assert balances(db_session, business) == {"cash": 4000}

    transactions = db_session.query(Transaction).filter_by(business_id=business.id).all()
    assert [tx.type for tx in transactions].count(TransactionType.CASH_SALE) == 0
    assert [tx.type for tx in transactions].count(TransactionType.CREDIT_SALE) == 1
    assert [tx.type for tx in transactions].count(TransactionType.CUSTOMER_REPAYMENT) == 1
    assert audit_business_balances(db_session, business.id).consistent is True


def test_expense_reduces_treasury_and_records_an_expense(db_session):
    business, conversation = make_merchant(db_session)
    result, _ = confirm(
        db_session,
        business,
        conversation,
        [draft(amount=3000, transaction_type=TransactionType.EXPENSE, category="transport")],
    )

    assert result.transactions[0].type == TransactionType.EXPENSE
    assert balances(db_session, business) == {"cash": -3000}
    assert audit_business_balances(db_session, business.id).consistent is True


def test_personal_withdrawal_is_not_a_professional_expense(db_session):
    business, conversation = make_merchant(db_session)
    confirm(
        db_session,
        business,
        conversation,
        [
            draft(
                amount=7000,
                transaction_type=TransactionType.PERSONAL_WITHDRAWAL,
                payment_method=PaymentMethod.MOBILE_MONEY,
            )
        ],
    )

    assert balances(db_session, business) == {"mobile_money": -7000}
    transaction = db_session.query(Transaction).filter_by(business_id=business.id).one()
    assert transaction.type == TransactionType.PERSONAL_WITHDRAWAL
    assert (
        db_session.query(Transaction)
        .filter_by(business_id=business.id, type=TransactionType.EXPENSE)
        .count()
        == 0
    )
    assert audit_business_balances(db_session, business.id).consistent is True


def test_internal_transfer_moves_money_without_changing_total(db_session):
    business, conversation = make_merchant(db_session)
    result, _ = confirm(
        db_session,
        business,
        conversation,
        [
            draft(
                amount=10000,
                transaction_type=TransactionType.INTERNAL_TRANSFER,
                payment_method=PaymentMethod.UNKNOWN,
                source_account="cash",
                destination_account="mobile_money",
            )
        ],
    )

    assert balances(db_session, business) == {"cash": -10000, "mobile_money": 10000}
    assert sum(balances(db_session, business).values()) == 0

    transaction = result.transactions[0]
    assert transaction.account_id is not None
    assert transaction.counter_account_id is not None
    assert transaction.account_id != transaction.counter_account_id
    assert audit_business_balances(db_session, business.id).consistent is True


def test_internal_transfer_reverse_direction(db_session):
    business, conversation = make_merchant(db_session)
    confirm(
        db_session,
        business,
        conversation,
        [
            draft(
                amount=6000,
                transaction_type=TransactionType.INTERNAL_TRANSFER,
                payment_method=PaymentMethod.UNKNOWN,
                source_account="mobile_money",
                destination_account="cash",
            )
        ],
    )

    assert balances(db_session, business) == {"cash": 6000, "mobile_money": -6000}
    assert audit_business_balances(db_session, business.id).consistent is True


def test_stock_purchase_is_not_an_expense_or_cogs(db_session):
    business, conversation = make_merchant(db_session)
    result, _ = confirm(
        db_session,
        business,
        conversation,
        [
            draft(
                amount=20000,
                transaction_type=TransactionType.STOCK_PURCHASE,
                category="stock",
            )
        ],
    )

    assert result.transactions[0].type == TransactionType.STOCK_PURCHASE
    assert balances(db_session, business) == {"cash": -20000}
    assert (
        db_session.query(Transaction)
        .filter_by(business_id=business.id, type=TransactionType.EXPENSE)
        .count()
        == 0
    )
    # No COGS / net-profit computation exists: stock is not converted into an expense.
    assert audit_business_balances(db_session, business.id).consistent is True


def test_supplier_payment_is_distinct_from_stock_purchase(db_session):
    business, conversation = make_merchant(db_session)
    result, _ = confirm(
        db_session,
        business,
        conversation,
        [
            draft(
                amount=50000,
                transaction_type=TransactionType.SUPPLIER_PAYMENT,
                supplier_name="Ali",
            )
        ],
    )

    assert result.transactions[0].type == TransactionType.SUPPLIER_PAYMENT
    assert balances(db_session, business) == {"cash": -50000}
    assert (
        db_session.query(Transaction)
        .filter_by(business_id=business.id, type=TransactionType.STOCK_PURCHASE)
        .count()
        == 0
    )
    assert audit_business_balances(db_session, business.id).consistent is True


# ---------------------------------------------------------------------------
# 2. Integrity and security invariants
# ---------------------------------------------------------------------------


def test_repeated_confirmation_creates_no_duplicate_and_no_balance_change(db_session):
    business, conversation = make_merchant(db_session)
    _, pending = confirm(db_session, business, conversation, [draft(amount=25000)])

    reloaded = db_session.get(PendingConfirmation, pending.id)
    second = confirm_pending(db_session, pending=reloaded, now=NOW + timedelta(minutes=2))
    db_session.commit()

    assert second.ok is False
    assert "déjà été confirmée" in second.message
    assert db_session.query(Transaction).filter_by(business_id=business.id).count() == 1
    assert balances(db_session, business) == {"cash": 25000}
    assert audit_business_balances(db_session, business.id).consistent is True


def test_cancelled_confirmation_has_no_financial_effect(db_session):
    business, conversation = make_merchant(db_session)
    pending = make_pending(db_session, business, conversation, [draft(amount=25000)])

    result = cancel_pending(db_session, pending=pending, now=NOW + timedelta(minutes=1))
    db_session.commit()

    assert result.ok is True
    assert pending.status == PendingConfirmationStatus.CANCELLED
    assert db_session.query(Transaction).filter_by(business_id=business.id).count() == 0
    assert db_session.query(FinancialAccount).filter_by(business_id=business.id).count() == 0


def test_confirmed_transaction_cannot_be_corrected_or_cancelled(db_session):
    business, conversation = make_merchant(db_session)
    result, pending = confirm(db_session, business, conversation, [draft(amount=25000)])
    transaction = result.transactions[0]

    correction = apply_correction(
        db_session, pending=pending, text="montant 30000", now=NOW + timedelta(minutes=2)
    )
    db_session.commit()
    cancellation = cancel_pending(db_session, pending=pending, now=NOW + timedelta(minutes=3))
    db_session.commit()

    assert correction.ok is False
    assert cancellation.ok is False
    db_session.refresh(transaction)
    assert transaction.amount == 25000
    assert balances(db_session, business) == {"cash": 25000}


def test_fractional_xof_amount_is_rejected(db_session):
    """Mission 2 - Precision financiere : aucun montant XOF fractionnaire."""
    with pytest.raises(ValidationError):
        draft(amount=100.5)
    with pytest.raises(ValidationError):
        draft(amount="100.5")
    result = validate_operations([])
    assert result.ok is False


def test_invalid_amounts_are_rejected_at_schema_and_database_levels(db_session):
    with pytest.raises(ValidationError):
        draft(amount=0)
    with pytest.raises(ValidationError):
        draft(amount=-500)

    unsupported = validate_operations([draft(currency="EUR")])
    assert unsupported.ok is False
    assert any("unsupported_currency" in error for error in unsupported.errors)

    business, _ = make_merchant(db_session)
    db_session.add(
        Transaction(
            business_id=business.id,
            type=TransactionType.CASH_SALE,
            amount=-100,
            occurred_at=NOW,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
    assert db_session.query(Transaction).filter_by(business_id=business.id).count() == 0


def test_sqlite_foreign_keys_are_enforced(db_session):
    assert db_session.execute(text("PRAGMA foreign_keys")).scalar() == 1

    db_session.add(Customer(business_id="missing-business", name="Orphan", normalized_name="orphan"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_expired_confirmation_records_nothing(db_session):
    business, conversation = make_merchant(db_session)
    pending = make_pending(db_session, business, conversation, [draft(amount=25000)])

    result = confirm_pending(db_session, pending=pending, now=NOW + timedelta(hours=2))
    db_session.commit()

    assert result.ok is False
    assert pending.status == PendingConfirmationStatus.EXPIRED
    assert db_session.query(Transaction).filter_by(business_id=business.id).count() == 0
    assert db_session.query(FinancialAccount).filter_by(business_id=business.id).count() == 0


def test_two_merchants_are_isolated(db_session):
    business_a, conversation_a = make_merchant(db_session, tag="a")
    business_b, conversation_b = make_merchant(db_session, tag="b")

    confirm(
        db_session,
        business_a,
        conversation_a,
        [
            draft(
                amount=10000,
                transaction_type=TransactionType.CREDIT_SALE,
                payment_method=PaymentMethod.UNKNOWN,
                customer_name="Ama",
            )
        ],
    )
    confirm(db_session, business_b, conversation_b, [draft(amount=5000)])

    customer_a = db_session.query(Customer).filter_by(business_id=business_a.id).one()
    assert customer_a.name == "Ama"
    assert db_session.query(Customer).filter_by(business_id=business_b.id).count() == 0

    assert balances(db_session, business_a) == {}
    assert balances(db_session, business_b) == {"cash": 5000}
    assert (
        db_session.query(Transaction).filter_by(business_id=business_a.id).count() == 1
    )
    assert (
        db_session.query(Transaction).filter_by(business_id=business_b.id).count() == 1
    )

    # B cannot repay A's receivable: the open receivable is scoped to business A.
    pending_b = make_pending(
        db_session,
        business_b,
        conversation_b,
        [
            draft(
                amount=4000,
                transaction_type=TransactionType.CUSTOMER_REPAYMENT,
                customer_name="Ama",
            )
        ],
    )
    repayment_b = confirm_pending(db_session, pending=pending_b, now=NOW + timedelta(minutes=1))
    db_session.commit()
    assert repayment_b.ok is False
    assert db_session.query(CustomerReceivable).filter_by(business_id=business_b.id).count() == 0
    receivable_a = db_session.query(CustomerReceivable).filter_by(business_id=business_a.id).one()
    assert receivable_a.outstanding_amount == 10000


def test_balances_reconcile_with_recorded_movements_and_detect_drift(db_session):
    business, conversation = make_merchant(db_session)
    operations = [
        draft(1, amount=25000),
        draft(
            2,
            amount=15000,
            transaction_type=TransactionType.MOBILE_MONEY_SALE,
            payment_method=PaymentMethod.MOBILE_MONEY,
        ),
        draft(
            3,
            amount=10000,
            transaction_type=TransactionType.CREDIT_SALE,
            payment_method=PaymentMethod.UNKNOWN,
            customer_name="Kossi",
        ),
        draft(4, amount=3000, transaction_type=TransactionType.EXPENSE, category="transport"),
        draft(5, amount=20000, transaction_type=TransactionType.STOCK_PURCHASE, category="stock"),
        draft(
            6,
            amount=5000,
            transaction_type=TransactionType.SUPPLIER_PAYMENT,
            payment_method=PaymentMethod.MOBILE_MONEY,
        ),
        draft(
            7,
            amount=2000,
            transaction_type=TransactionType.PERSONAL_WITHDRAWAL,
            payment_method=PaymentMethod.MOBILE_MONEY,
        ),
        draft(
            8,
            amount=4000,
            transaction_type=TransactionType.INTERNAL_TRANSFER,
            payment_method=PaymentMethod.UNKNOWN,
            source_account="cash",
            destination_account="mobile_money",
        ),
        draft(
            9,
            amount=4000,
            transaction_type=TransactionType.CUSTOMER_REPAYMENT,
            customer_name="Kossi",
        ),
    ]
    confirm(db_session, business, conversation, operations)

    audit = audit_business_balances(db_session, business.id)
    assert audit.recorded == {"cash": 2000, "mobile_money": 12000}
    assert audit.theoretical == audit.recorded
    assert audit.differences == {"cash": 0, "mobile_money": 0}
    assert audit.unassigned_transactions == 0
    assert audit.consistent is True

    # Simulate drift: the audit must surface it instead of trusting current_balance.
    cash_account = (
        db_session.query(FinancialAccount)
        .filter_by(business_id=business.id, account_type="cash")
        .one()
    )
    cash_account.current_balance += 100
    db_session.commit()

    drifted = audit_business_balances(db_session, business.id)
    assert drifted.consistent is False
    assert drifted.differences["cash"] == 100


# ---------------------------------------------------------------------------
# 3. WhatsApp pipeline regression checks for the fixed paths
# ---------------------------------------------------------------------------


def test_whatsapp_credit_sale_clarification_accepts_customer_name(client):
    number = "+22893000001"
    bootstrap(client, number)

    clarification = send(client, number, "J'ai vendu 10 000 à crédit")
    assert clarification["state"] == "awaiting_clarification"

    preview = send(client, number, "Kossi")
    assert preview["state"] == "awaiting_transaction_confirmation"
    assert "Kossi" in preview["outbound_messages"][0]["body_text"]

    confirmed = send(client, number, "1")
    assert confirmed["state"] == "idle"
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["type"] == "credit_sale"


def test_whatsapp_internal_transfer_reaches_confirmation_and_persists(client):
    number = "+22893000002"
    bootstrap(client, number)

    preview = send(client, number, "J'ai transféré 10 000 de la caisse vers le mobile money")
    assert preview["state"] == "awaiting_transaction_confirmation"
    body = preview["outbound_messages"][0]["body_text"]
    assert "Transfert interne" in body
    assert "cash -> mobile_money" in body

    confirmed = send(client, number, "1")
    assert confirmed["state"] == "idle"
    assert "enregistré" in confirmed["outbound_messages"][0]["body_text"].lower()

    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["type"] == "internal_transfer"
    assert txs[0]["amount"] == 10000
