"""P0-2 — signes des annulations dans les ventilations et les créances.

Une opération annulée conserve son type d'origine, mais ses effets doivent
être inversés partout : totaux, catégories de dépenses, remboursements de
créances et reconstitution des soldes historiques. Aucun double comptage.
"""

from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

from app.models.accounting import DailyAccountClose
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.merchant import Business, FinancialAccount
from app.services import assistant_insights
from app.services import business_advisor
from app.services.financial_snapshot_service import build_reconciliation_snapshot


def _account(db, business_id: str, opening_balance: int = 0) -> FinancialAccount:
    account = FinancialAccount(
        business_id=business_id,
        name="Caisse cash",
        account_type="cash",
        currency="XOF",
        opening_balance=opening_balance,
        current_balance=opening_balance,
        created_at=datetime.now(timezone.utc) - timedelta(days=30),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(account)
    db.flush()
    return account


def _customer(db, business_id: str, name: str) -> Customer:
    customer = Customer(
        business_id=business_id,
        name=name,
        normalized_name=name.lower(),
    )
    db.add(customer)
    db.flush()
    return customer


def _receivable(
    db,
    *,
    business_id: str,
    customer_id: str,
    outstanding: int,
    status: str = "open",
    original: int | None = None,
    due_date: datetime | None = None,
    created_at: datetime | None = None,
) -> CustomerReceivable:
    receivable = CustomerReceivable(
        business_id=business_id,
        customer_id=customer_id,
        original_amount=original if original is not None else max(outstanding, 1),
        outstanding_amount=outstanding,
        due_date=due_date,
        status=status,
        created_at=created_at or (datetime.now(timezone.utc) - timedelta(days=10)),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(receivable)
    db.flush()
    return receivable


def _transaction(
    db,
    *,
    business_id: str,
    account_id: str,
    transaction_type: TransactionType,
    amount: int,
    occurred_at: datetime,
    category: str = "test",
    related_receivable_id: str | None = None,
    reversal_of_id: str | None = None,
) -> Transaction:
    transaction = Transaction(
        business_id=business_id,
        account_id=account_id,
        related_receivable_id=related_receivable_id,
        reversal_of_id=reversal_of_id,
        type=transaction_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category=category,
        occurred_at=occurred_at,
    )
    db.add(transaction)
    db.flush()
    return transaction


def _close(
    db, *, business_id: str, account_id: str, close_date: date
) -> DailyAccountClose:
    close = DailyAccountClose(
        business_id=business_id,
        account_id=account_id,
        close_date=close_date,
        theoretical_balance=0,
        declared_balance=0,
        difference=0,
        idempotency_key=f"test-close-{uuid4()}",
        closed_at=datetime.combine(close_date, time(18, 0), tzinfo=timezone.utc),
    )
    db.add(close)
    db.flush()
    return close


def test_snapshot_repayment_total_is_net_of_reversal(auth_context, db_session):
    business_id = auth_context["business_id"]
    account = _account(db_session, business_id)
    customer = _customer(db_session, business_id, "Koffi")
    receivable = _receivable(
        db_session,
        business_id=business_id,
        customer_id=customer.id,
        outstanding=10000,
        original=10000,
    )
    today = date.today()
    now = datetime.combine(today, time(10, 0), tzinfo=timezone.utc)
    repayment = _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CUSTOMER_REPAYMENT,
        amount=3000,
        occurred_at=now,
        category="remboursement_client",
        related_receivable_id=receivable.id,
    )
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CUSTOMER_REPAYMENT,
        amount=3000,
        occurred_at=now + timedelta(hours=1),
        category="remboursement_client",
        related_receivable_id=receivable.id,
        reversal_of_id=repayment.id,
    )
    close = _close(db_session, business_id=business_id, account_id=account.id, close_date=today)

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    assert snapshot.receivables.repayments_total == 0
    assert snapshot.receivables.repayments_count == 0
    assert snapshot.activity.repayments_total == 0
    assert snapshot.quality.receivable_history_inconsistent is False


def test_historical_receivable_ignores_reversed_after_close_repayment(
    auth_context, db_session
):
    business_id = auth_context["business_id"]
    account = _account(db_session, business_id)
    customer = _customer(db_session, business_id, "Awa")
    receivable = _receivable(
        db_session,
        business_id=business_id,
        customer_id=customer.id,
        outstanding=10000,
        original=10000,
    )
    close_date = date.today() - timedelta(days=3)
    after_close = datetime.combine(
        date.today() - timedelta(days=2), time(9, 0), tzinfo=timezone.utc
    )
    repayment = _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CUSTOMER_REPAYMENT,
        amount=2000,
        occurred_at=after_close,
        category="remboursement_client",
        related_receivable_id=receivable.id,
    )
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CUSTOMER_REPAYMENT,
        amount=2000,
        occurred_at=after_close + timedelta(hours=1),
        category="remboursement_client",
        related_receivable_id=receivable.id,
        reversal_of_id=repayment.id,
    )
    close = _close(
        db_session, business_id=business_id, account_id=account.id, close_date=close_date
    )

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    assert snapshot.receivables.total_outstanding == 10000
    assert snapshot.quality.receivable_history_inconsistent is False
    assert "receivable_history_inconsistent" not in snapshot.quality.warnings


def test_advisor_expense_categories_do_not_count_reversed_expenses(
    auth_context, db_session
):
    business = db_session.get(Business, auth_context["business_id"])
    account = _account(db_session, auth_context["business_id"])
    now = datetime.now(timezone.utc)
    previous_expense = _transaction(
        db_session,
        business_id=business.id,
        account_id=account.id,
        transaction_type=TransactionType.EXPENSE,
        amount=3000,
        occurred_at=now - timedelta(days=10),
        category="transport",
    )
    _transaction(
        db_session,
        business_id=business.id,
        account_id=account.id,
        transaction_type=TransactionType.EXPENSE,
        amount=3000,
        occurred_at=now,
        category="transport",
        reversal_of_id=previous_expense.id,
    )
    _transaction(
        db_session,
        business_id=business.id,
        account_id=account.id,
        transaction_type=TransactionType.EXPENSE,
        amount=1500,
        occurred_at=now,
        category="loyer",
    )
    today = now.date()

    advisor_categories = business_advisor._expense_categories(
        db_session, business=business, start=today, end=today
    )
    insight_categories = assistant_insights._top_expense_categories(
        db_session, business_id=business.id, start=today, end=today
    )

    assert advisor_categories == [("loyer", 1500)]
    assert insight_categories == [("loyer", 1500)]


def test_advisor_receivables_use_central_helper_and_exclude_inconsistent_rows(
    auth_context, db_session
):
    business_id = auth_context["business_id"]
    valid_customer = _customer(db_session, business_id, "Koffi")
    settled_customer = _customer(db_session, business_id, "Ama")
    unknown_customer = _customer(db_session, business_id, "Inconnu")
    _receivable(
        db_session,
        business_id=business_id,
        customer_id=valid_customer.id,
        outstanding=5000,
        status="partially_paid",
        original=10000,
    )
    _receivable(
        db_session,
        business_id=business_id,
        customer_id=settled_customer.id,
        outstanding=3000,
        status="settled",
        original=3000,
    )
    _receivable(
        db_session,
        business_id=business_id,
        customer_id=unknown_customer.id,
        outstanding=2000,
        status="en_attente",
        original=2000,
    )

    total, rows = business_advisor._receivables(db_session, business_id=business_id)

    assert total == 5000
    assert [row.customer_name for row in rows] == ["Koffi"]
