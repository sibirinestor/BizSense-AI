"""Corpus finalisation — 20 données manquantes ou incohérentes."""

import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import pytest

from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.merchant import Business, FinancialAccount
from app.services import business_advisor
from app.services.activity_aggregator import aggregate_activity
from app.services.business_reasoning_service import build_diagnostic
from app.services.financial_calendar import business_today, week_bounds
from app.services.receivable_rules import has_inconsistent_receivable_state
from app.services.transaction_extraction import DeterministicTransactionExtractor

CORPUS_DIR = Path(__file__).parent / "corpus" / "ai_finalization"
CASES = json.loads((CORPUS_DIR / "data_quality.json").read_text(encoding="utf-8"))["cases"]

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)


def _extract(text: str):
    extractor = DeterministicTransactionExtractor(default_timezone="Africa/Lome")
    return extractor.extract(text, now=NOW)


def _account(db, business_id: str, name="Caisse") -> FinancialAccount:
    account = FinancialAccount(
        business_id=business_id,
        name=name,
        account_type="cash",
        currency="XOF",
        opening_balance=0,
        current_balance=0,
        created_at=datetime.now(timezone.utc) - timedelta(days=30),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(account)
    db.flush()
    return account


def _customer(db, business_id: str, name: str) -> Customer:
    customer = Customer(business_id=business_id, name=name, normalized_name=name.lower())
    db.add(customer)
    db.flush()
    return customer


def _receivable(db, *, business_id, customer_id, outstanding, status="open", original=10000):
    row = CustomerReceivable(
        business_id=business_id,
        customer_id=customer_id,
        original_amount=original,
        outstanding_amount=outstanding,
        status=status,
        created_at=datetime.now(timezone.utc) - timedelta(days=10),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(row)
    db.flush()
    return row


def _transaction(
    db, *, business_id, account_id, transaction_type, amount, occurred_at,
    category="transport", reversal_of_id=None,
):
    row = Transaction(
        business_id=business_id,
        account_id=account_id,
        type=transaction_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category=category,
        occurred_at=occurred_at,
        reversal_of_id=reversal_of_id,
    )
    db.add(row)
    db.flush()
    return row


@pytest.mark.parametrize("case", [c for c in CASES if c["kind"] == "extraction"], ids=lambda c: c["id"])
def test_data_quality_extraction_cases(case):
    expect = case["expect"]
    result = _extract(case["text"])

    assert result.needs_clarification is expect.get("needs_clarification", True)
    if expect.get("no_operations"):
        assert result.operations == []
    if "operations" in expect:
        assert len(result.operations) == expect["operations"]
    if "error" in expect:
        assert expect["error"] in result.errors
    if expect.get("op_clarification") and result.operations:
        assert result.operations[0].needs_clarification is True


def test_data_quality_db_settled_with_outstanding(auth_context, db_session):
    business_id = auth_context["business_id"]
    customer = _customer(db_session, business_id, "Koffi")
    _receivable(db_session, business_id=business_id, customer_id=customer.id, outstanding=5000, status="settled")

    rows = db_session.query(CustomerReceivable).filter(CustomerReceivable.business_id == business_id).all()
    assert len(rows) == 1
    assert has_inconsistent_receivable_state(rows[0]) is True
    open_rows = business_advisor._receivables(db_session, business_id=business_id)[1]
    assert open_rows == []


def test_data_quality_db_open_without_outstanding(auth_context, db_session):
    business_id = auth_context["business_id"]
    customer = _customer(db_session, business_id, "Ama")
    _receivable(db_session, business_id=business_id, customer_id=customer.id, outstanding=0, status="open")

    rows = db_session.query(CustomerReceivable).filter(CustomerReceivable.business_id == business_id).all()
    assert has_inconsistent_receivable_state(rows[0]) is True
    assert business_advisor._receivables(db_session, business_id=business_id)[0] == 0


def test_data_quality_db_unknown_status(auth_context, db_session):
    business_id = auth_context["business_id"]
    customer = _customer(db_session, business_id, "Koffi")
    _receivable(db_session, business_id=business_id, customer_id=customer.id, outstanding=5000, status="en_attente")

    rows = db_session.query(CustomerReceivable).filter(CustomerReceivable.business_id == business_id).all()
    assert has_inconsistent_receivable_state(rows[0]) is True
    assert business_advisor._receivables(db_session, business_id=business_id)[0] == 0


def test_data_quality_db_legacy_partial(auth_context, db_session):
    business_id = auth_context["business_id"]
    customer = _customer(db_session, business_id, "Koffi")
    _receivable(db_session, business_id=business_id, customer_id=customer.id, outstanding=5000, status="partial", original=10000)

    total, _rows = business_advisor._receivables(db_session, business_id=business_id)
    assert total == 5000


def test_data_quality_db_reversed_expense(auth_context, db_session):
    business_id = auth_context["business_id"]
    account = _account(db_session, business_id)
    today = business_today(db_session.get(Business, business_id))
    start, _ = week_bounds(today)
    moment = datetime.combine(today, time(10, 0), tzinfo=timezone.utc)
    original = _transaction(
        db_session, business_id=business_id, account_id=account.id,
        transaction_type=TransactionType.EXPENSE, amount=5000, occurred_at=moment,
    )
    _transaction(
        db_session, business_id=business_id, account_id=account.id,
        transaction_type=TransactionType.EXPENSE, amount=5000, occurred_at=moment + timedelta(hours=1),
        reversal_of_id=original.id,
    )

    categories = business_advisor._expense_categories(
        db_session, business=db_session.get(Business, business_id), start=start, end=today
    )
    assert all(label != "transport" for label, _amount in categories)


def test_data_quality_db_reversed_repayment(auth_context, db_session):
    business_id = auth_context["business_id"]
    account = _account(db_session, business_id)
    customer = _customer(db_session, business_id, "Koffi")
    receivable = _receivable(db_session, business_id=business_id, customer_id=customer.id, outstanding=5000, status="open", original=5000)
    moment = datetime.combine(business_today(db_session.get(Business, business_id)), time(10, 0), tzinfo=timezone.utc)
    repayment = _transaction(
        db_session, business_id=business_id, account_id=account.id,
        transaction_type=TransactionType.CUSTOMER_REPAYMENT, amount=3000, occurred_at=moment,
        category="remboursement_client",
    )
    repayment.related_receivable_id = receivable.id
    db_session.flush()
    reversal = _transaction(
        db_session, business_id=business_id, account_id=account.id,
        transaction_type=TransactionType.CUSTOMER_REPAYMENT, amount=3000, occurred_at=moment + timedelta(hours=1),
        category="remboursement_client", reversal_of_id=repayment.id,
    )
    reversal.related_receivable_id = receivable.id
    db_session.flush()

    transactions = db_session.query(Transaction).filter(Transaction.business_id == business_id).all()
    totals = aggregate_activity(transactions)
    assert totals.repayments_total == 0


def test_data_quality_db_cross_business(auth_context, db_session):
    business_id = auth_context["business_id"]
    other = Business(owner_user_id=auth_context["user"]["id"], name="Autre", timezone="Africa/Lome", currency="XOF")
    db_session.add(other)
    db_session.flush()

    mine = _account(db_session, business_id, "Caisse A")
    theirs = _account(db_session, other.id, "Caisse B")
    today = business_today(db_session.get(Business, business_id))
    moment = datetime.combine(today, time(10, 0), tzinfo=timezone.utc)
    _transaction(db_session, business_id=business_id, account_id=mine.id, transaction_type=TransactionType.EXPENSE, amount=1000, occurred_at=moment, category="loyer")
    _transaction(db_session, business_id=other.id, account_id=theirs.id, transaction_type=TransactionType.EXPENSE, amount=9000, occurred_at=moment, category="carburant")

    start, _ = week_bounds(today)
    categories = business_advisor._expense_categories(
        db_session, business=db_session.get(Business, business_id), start=start, end=today
    )
    labels = {label for label, _amount in categories}
    assert "carburant" not in labels
    assert "loyer" in labels


def test_data_quality_db_inconsistent_receivable(auth_context, db_session):
    business_id = auth_context["business_id"]
    customer = _customer(db_session, business_id, "Koffi")
    _receivable(db_session, business_id=business_id, customer_id=customer.id, outstanding=5000, status="settled")

    diagnostic = build_diagnostic(
        db_session, business_id=business_id, kind="data_quality",
        today=business_today(db_session.get(Business, business_id)),
    )
    assert diagnostic is not None
    message = diagnostic.as_message()
    assert "incohérente" in message.lower() or "incohérentes" in message.lower()
    assert "settled_with_positive_outstanding" in message
    assert "5000" not in message
