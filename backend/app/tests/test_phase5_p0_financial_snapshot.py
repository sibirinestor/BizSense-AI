from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import pytest

from app.models.accounting import AccountBalanceDeclaration, DailyAccountClose
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.merchant import FinancialAccount
from app.services import financial_snapshot_service as snapshot_service
from app.services.financial_snapshot_service import (
    FinancialSnapshotError,
    build_reconciliation_snapshot,
    canonical_snapshot_json,
    compute_snapshot_hash,
)
from app.tests.conftest import register_user


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _account(
    db,
    *,
    business_id: str,
    name: str = "Caisse cash",
    account_type: str = "cash",
    opening_balance: int = 0,
    created_at: datetime | None = None,
) -> FinancialAccount:
    account = FinancialAccount(
        business_id=business_id,
        name=name,
        account_type=account_type,
        currency="XOF",
        opening_balance=opening_balance,
        current_balance=opening_balance,
        created_at=created_at or (_now() - timedelta(days=30)),
        updated_at=_now(),
    )
    db.add(account)
    db.flush()
    return account


def _transaction(
    db,
    *,
    business_id: str,
    account_id: str | None,
    transaction_type: TransactionType,
    amount: int,
    occurred_at: datetime,
    description: str | None = None,
    category: str | None = "test",
    counter_account_id: str | None = None,
    related_receivable_id: str | None = None,
    reversal_of_id: str | None = None,
) -> Transaction:
    transaction = Transaction(
        business_id=business_id,
        account_id=account_id,
        counter_account_id=counter_account_id,
        related_receivable_id=related_receivable_id,
        reversal_of_id=reversal_of_id,
        type=transaction_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category=category,
        description=description,
        occurred_at=occurred_at,
    )
    db.add(transaction)
    db.flush()
    return transaction


def _close(
    db,
    *,
    business_id: str,
    account_id: str,
    close_date: date,
    theoretical_balance: int,
    declared_balance: int,
    difference: int | None = None,
) -> DailyAccountClose:
    close = DailyAccountClose(
        business_id=business_id,
        account_id=account_id,
        close_date=close_date,
        theoretical_balance=theoretical_balance,
        declared_balance=declared_balance,
        difference=(
            declared_balance - theoretical_balance
            if difference is None
            else difference
        ),
        currency="XOF",
        status="closed",
        idempotency_key=f"test-close-{uuid4().hex}",
        closed_at=_now(),
    )
    db.add(close)
    db.flush()
    return close


def _declaration(
    db,
    *,
    business_id: str,
    account_id: str,
    declared_balance: int,
    theoretical_balance: int,
    declared_at: datetime,
) -> AccountBalanceDeclaration:
    declaration = AccountBalanceDeclaration(
        business_id=business_id,
        account_id=account_id,
        declared_balance=declared_balance,
        theoretical_balance=theoretical_balance,
        difference=declared_balance - theoretical_balance,
        currency="XOF",
        declared_at=declared_at,
        source="api",
        idempotency_key=f"test-decl-{uuid4().hex}",
    )
    db.add(declaration)
    db.flush()
    return declaration


def _fingerprint(db) -> tuple:
    accounts = tuple(
        sorted(
            (account.id, account.current_balance, account.opening_balance)
            for account in db.query(FinancialAccount).all()
        )
    )
    closes = tuple(
        sorted(
            (
                close.id,
                close.theoretical_balance,
                close.declared_balance,
                close.difference,
            )
            for close in db.query(DailyAccountClose).all()
        )
    )
    receivables = tuple(
        sorted(
            (receivable.id, receivable.outstanding_amount, receivable.status)
            for receivable in db.query(CustomerReceivable).all()
        )
    )
    declarations = tuple(
        sorted(
            (declaration.id, declaration.declared_balance, declaration.difference)
            for declaration in db.query(AccountBalanceDeclaration).all()
        )
    )
    return (
        db.query(Transaction).count(),
        accounts,
        closes,
        receivables,
        declarations,
    )


def test_balanced_snapshot_is_deterministic_and_read_only(auth_context, db_session):
    business_id = auth_context["business_id"]
    today = date.today()
    account = _account(db_session, business_id=business_id, opening_balance=5000)
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CASH_SALE,
        amount=2000,
        occurred_at=datetime.combine(today, time(9, 0), tzinfo=timezone.utc),
        description="Vente du matin, client +22890000000 et test@example.com",
    )
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=today,
        theoretical_balance=7000,
        declared_balance=7000,
    )
    before = _fingerprint(db_session)

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    assert _fingerprint(db_session) == before
    assert snapshot.schema_version == "p0b-1"
    assert snapshot.period.start_date == today - timedelta(days=6)
    assert snapshot.period.end_date == today
    assert snapshot.period.days == 7
    assert snapshot.close.difference == 0
    assert snapshot.close.difference_definition == "declared_minus_theoretical"
    assert snapshot.activity.transaction_count == 1
    assert snapshot.activity.sales_total == 2000
    assert snapshot.activity.inflow_total == 2000
    assert snapshot.activity.outflow_total == 0
    assert snapshot.activity.net_treasury_delta == 2000
    assert snapshot.references["close.theoretical_balance"] == 7000
    assert snapshot.references["close.declared_balance"] == 7000
    assert snapshot.references["close.difference"] == 0
    assert snapshot.quality.sufficient_for_analysis is True

    hashed = compute_snapshot_hash(snapshot)
    assert len(hashed) == 64
    assert hashed == compute_snapshot_hash(
        build_reconciliation_snapshot(
            db_session, business_id=business_id, close_id=close.id
        )
    )
    canonical = canonical_snapshot_json(snapshot)
    assert '"close.difference":0' in canonical.replace(" ", "")
    assert "+22890000000" not in canonical
    assert "test@example.com" not in canonical
    assert "[numéro]" in canonical
    assert "[email]" in canonical


@pytest.mark.parametrize(
    ("declared_balance", "expected_difference"),
    [(7500, 500), (6500, -500)],
)
def test_positive_and_negative_differences_are_preserved(
    auth_context, db_session, declared_balance, expected_difference
):
    business_id = auth_context["business_id"]
    today = date.today()
    account = _account(db_session, business_id=business_id, opening_balance=7000)
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=today,
        theoretical_balance=7000,
        declared_balance=declared_balance,
    )

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    # Convention P0-A conservée : déclaré - théorique.
    assert snapshot.close.difference == expected_difference
    assert snapshot.references["close.difference"] == expected_difference
    account_snapshot = next(item for item in snapshot.accounts if item.id == account.id)
    assert account_snapshot.declared_balance == declared_balance
    assert account_snapshot.difference == expected_difference


def test_missing_transaction_days_are_reported(auth_context, db_session):
    business_id = auth_context["business_id"]
    today = date.today()
    account = _account(db_session, business_id=business_id, opening_balance=1000)
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CASH_SALE,
        amount=500,
        occurred_at=datetime.combine(today, time(10, 0), tzinfo=timezone.utc),
    )
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=today,
        theoretical_balance=1500,
        declared_balance=1500,
    )

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    assert len(snapshot.quality.days_without_transactions) == 6
    assert today not in snapshot.quality.days_without_transactions
    assert "missing_transaction_days" in snapshot.quality.warnings
    assert snapshot.quality.sufficient_for_analysis is True


def test_close_without_meaningful_data_is_insufficient(auth_context, db_session):
    business_id = auth_context["business_id"]
    account = _account(db_session, business_id=business_id, opening_balance=0)
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=date.today(),
        theoretical_balance=0,
        declared_balance=0,
    )

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    assert snapshot.quality.sufficient_for_analysis is False
    assert snapshot.quality.insufficiency_reasons == [
        "no_confirmed_transactions",
        "no_non_zero_account_balances",
        "no_open_receivables",
    ]
    assert "no_transactions_in_period" in snapshot.quality.warnings
    assert snapshot.activity.transaction_count == 0
    assert snapshot.activity.transactions == []
    assert len(snapshot.activity.daily) == 7
    assert compute_snapshot_hash(snapshot) == compute_snapshot_hash(
        build_reconciliation_snapshot(
            db_session, business_id=business_id, close_id=close.id
        )
    )


def test_cross_business_close_is_rejected(auth_context, raw_client, db_session):
    other = register_user(raw_client, email="snapshot-other@example.com")
    other_account = _account(
        db_session, business_id=other["business_id"], name="Caisse autre"
    )
    other_close = _close(
        db_session,
        business_id=other["business_id"],
        account_id=other_account.id,
        close_date=date.today(),
        theoretical_balance=0,
        declared_balance=0,
    )

    with pytest.raises(FinancialSnapshotError) as exc:
        build_reconciliation_snapshot(
            db_session,
            business_id=auth_context["business_id"],
            close_id=other_close.id,
        )
    assert exc.value.status_code == 404
    assert "introuvable" in exc.value.message.lower()


def test_hash_ignores_movements_after_close_but_changes_with_period_data(
    auth_context, db_session
):
    business_id = auth_context["business_id"]
    today = date.today()
    account = _account(db_session, business_id=business_id, opening_balance=1000)
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=today,
        theoretical_balance=1000,
        declared_balance=1000,
    )

    initial = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )
    initial_hash = compute_snapshot_hash(initial)

    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CASH_SALE,
        amount=200,
        occurred_at=datetime.combine(
            today + timedelta(days=1), time(9, 0), tzinfo=timezone.utc
        ),
    )
    after_close = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )
    assert compute_snapshot_hash(after_close) == initial_hash
    assert after_close.activity.transaction_count == 0

    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CASH_SALE,
        amount=300,
        occurred_at=datetime.combine(today, time(11, 0), tzinfo=timezone.utc),
    )
    with_period_data = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )
    assert compute_snapshot_hash(with_period_data) != initial_hash
    assert with_period_data.activity.transaction_count == 1
    assert with_period_data.quality.close_theoretical_mismatch is True
    assert "close_theoretical_balance_mismatch" in with_period_data.quality.warnings


def test_receivables_are_reconstructed_at_close_and_customer_data_is_absent(
    auth_context, db_session
):
    business_id = auth_context["business_id"]
    close_date = date.today() - timedelta(days=1)
    account = _account(db_session, business_id=business_id, opening_balance=0)
    customer = Customer(
        business_id=business_id,
        name="Client Secret",
        normalized_name="client secret",
        phone_number="+22890000000",
        created_at=_now() - timedelta(days=30),
        updated_at=_now(),
    )
    db_session.add(customer)
    db_session.flush()
    receivable = CustomerReceivable(
        business_id=business_id,
        customer_id=customer.id,
        original_amount=10000,
        outstanding_amount=7000,
        currency="XOF",
        due_date=datetime.combine(
            close_date - timedelta(days=2), time(10, 0), tzinfo=timezone.utc
        ),
        status="partially_paid",
        created_at=_now() - timedelta(days=30),
        updated_at=_now(),
    )
    db_session.add(receivable)
    db_session.flush()
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CUSTOMER_REPAYMENT,
        amount=3000,
        occurred_at=datetime.combine(
            date.today(), time(9, 0), tzinfo=timezone.utc
        ),
        related_receivable_id=receivable.id,
        description="Remboursement après la clôture",
    )
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=close_date,
        theoretical_balance=0,
        declared_balance=0,
    )
    before = _fingerprint(db_session)

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    assert _fingerprint(db_session) == before
    assert snapshot.receivables.as_of_date == close_date
    assert snapshot.receivables.open_count == 1
    assert snapshot.receivables.overdue_count == 1
    assert snapshot.receivables.overdue_total == 10000
    assert snapshot.receivables.total_outstanding == 10000
    assert snapshot.receivables.repayments_total == 0
    assert snapshot.quality.sufficient_for_analysis is True
    canonical = canonical_snapshot_json(snapshot)
    assert "Client Secret" not in canonical
    assert "+22890000000" not in canonical
    assert "phone_number" not in canonical


def test_latest_declaration_before_close_is_used(auth_context, db_session):
    business_id = auth_context["business_id"]
    close_date = date.today() - timedelta(days=1)
    close_account = _account(
        db_session, business_id=business_id, name="Caisse", opening_balance=1000
    )
    other_account = _account(
        db_session,
        business_id=business_id,
        name="Mobile Money",
        account_type="mobile_money",
        opening_balance=2000,
    )
    early = _declaration(
        db_session,
        business_id=business_id,
        account_id=other_account.id,
        declared_balance=2200,
        theoretical_balance=2000,
        declared_at=datetime.combine(
            close_date - timedelta(days=5), time(18, 0), tzinfo=timezone.utc
        ),
    )
    _declaration(
        db_session,
        business_id=business_id,
        account_id=other_account.id,
        declared_balance=2500,
        theoretical_balance=2000,
        declared_at=datetime.combine(
            date.today(), time(12, 0), tzinfo=timezone.utc
        ),
    )
    close = _close(
        db_session,
        business_id=business_id,
        account_id=close_account.id,
        close_date=close_date,
        theoretical_balance=1000,
        declared_balance=1000,
    )

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    account_snapshot = next(
        item for item in snapshot.accounts if item.id == other_account.id
    )
    assert account_snapshot.declared_balance == 2200
    assert account_snapshot.difference == 200
    assert account_snapshot.declared_at == early.declared_at.replace(
        tzinfo=timezone.utc
    )


def test_transaction_details_are_capped_and_sanitized(
    auth_context, db_session, monkeypatch
):
    business_id = auth_context["business_id"]
    today = date.today()
    account = _account(db_session, business_id=business_id, opening_balance=0)
    for index in range(3):
        _transaction(
            db_session,
            business_id=business_id,
            account_id=account.id,
            transaction_type=TransactionType.CASH_SALE,
            amount=1000,
            occurred_at=datetime.combine(
                today, time(9 + index, 0), tzinfo=timezone.utc
            ),
            description=f"  vente {index}\nligne  ",
        )
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=today,
        theoretical_balance=3000,
        declared_balance=3000,
    )
    monkeypatch.setattr(snapshot_service, "MAX_TRANSACTION_DETAILS", 2)

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    assert snapshot.activity.transaction_count == 3
    assert snapshot.activity.sales_total == 3000
    assert len(snapshot.activity.transactions) == 2
    assert snapshot.quality.transactions_truncated is True
    assert "transaction_details_truncated" in snapshot.quality.warnings
    assert all("\n" not in (tx.description or "") for tx in snapshot.activity.transactions)
    assert snapshot.quality.uncategorized_transaction_count == 0


def test_reversal_of_prior_period_sale_yields_signed_negative_aggregates(
    auth_context, db_session
):
    """Une vente annulée née hors période rend les agrégats nets négatifs."""
    business_id = auth_context["business_id"]
    today = date.today()
    account = _account(db_session, business_id=business_id, opening_balance=5000)
    past_sale = _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CASH_SALE,
        amount=2000,
        occurred_at=datetime.combine(
            today - timedelta(days=10), time(10, 0), tzinfo=timezone.utc
        ),
        description="Vente de la période précédente",
    )
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CASH_SALE,
        amount=2000,
        occurred_at=datetime.combine(today, time(9, 0), tzinfo=timezone.utc),
        description="Annulation de la vente précédente",
        reversal_of_id=past_sale.id,
    )
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=today,
        theoretical_balance=5000,
        declared_balance=5000,
    )

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    assert snapshot.activity.transaction_count == 1
    assert snapshot.activity.cash_sales_total == -2000
    assert snapshot.activity.sales_total == -2000
    assert snapshot.activity.inflow_total == -2000
    assert snapshot.activity.outflow_total == 0
    assert snapshot.activity.net_treasury_delta == -2000
    cash_sale_stats = next(
        item
        for item in snapshot.activity.by_type
        if item.type == TransactionType.CASH_SALE
    )
    assert cash_sale_stats.gross_amount == 2000
    assert cash_sale_stats.inflow_total == -2000
    assert cash_sale_stats.outflow_total == 0
    today_stats = next(item for item in snapshot.activity.daily if item.date == today)
    assert today_stats.inflow_total == -2000
    assert today_stats.net_treasury_delta == -2000
    assert snapshot.accounts[0].theoretical_balance == 5000
    assert snapshot.quality.close_theoretical_mismatch is False


def test_reversal_of_prior_period_expense_yields_signed_negative_outflow(
    auth_context, db_session
):
    """Une dépense annulée née hors période rend la sortie nette négative."""
    business_id = auth_context["business_id"]
    today = date.today()
    account = _account(db_session, business_id=business_id, opening_balance=5000)
    past_expense = _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.EXPENSE,
        amount=1500,
        occurred_at=datetime.combine(
            today - timedelta(days=12), time(11, 0), tzinfo=timezone.utc
        ),
        description="Dépense de la période précédente",
    )
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.EXPENSE,
        amount=1500,
        occurred_at=datetime.combine(today, time(9, 30), tzinfo=timezone.utc),
        description="Annulation de la dépense précédente",
        reversal_of_id=past_expense.id,
    )
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=today,
        theoretical_balance=5000,
        declared_balance=5000,
    )

    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )

    assert snapshot.activity.expense_total == -1500
    assert snapshot.activity.inflow_total == 0
    assert snapshot.activity.outflow_total == -1500
    assert snapshot.activity.net_treasury_delta == 1500
    expense_stats = next(
        item
        for item in snapshot.activity.by_type
        if item.type == TransactionType.EXPENSE
    )
    assert expense_stats.gross_amount == 1500
    assert expense_stats.outflow_total == -1500
    today_stats = next(item for item in snapshot.activity.daily if item.date == today)
    assert today_stats.outflow_total == -1500
    assert today_stats.net_treasury_delta == 1500
    assert snapshot.accounts[0].theoretical_balance == 5000
    assert snapshot.quality.close_theoretical_mismatch is False


def test_invalid_close_difference_is_rejected(auth_context, db_session):
    business_id = auth_context["business_id"]
    account = _account(db_session, business_id=business_id, opening_balance=1000)
    close = _close(
        db_session,
        business_id=business_id,
        account_id=account.id,
        close_date=date.today(),
        theoretical_balance=1000,
        declared_balance=900,
        difference=999,
    )

    with pytest.raises(FinancialSnapshotError) as exc:
        build_reconciliation_snapshot(
            db_session, business_id=business_id, close_id=close.id
        )
    assert exc.value.status_code == 409
    assert "différence" in exc.value.message.lower()
