from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import create_engine, inspect, text

from app.models.accounting import DailyAccountClose
from app.models.audit import AuditLog
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount
from app.services.activity_aggregator import ActivityTotals
from app.services.completeness_rules import assess_completeness
from app.services.financial_integrity import compute_account_balances
from app.services.weekly_summary_service import (
    _has_negative_net_total,
    _possible_causes_and_questions,
    week_bounds,
)


BACKEND_DIR = Path(__file__).resolve().parents[2]
UTC = timezone.utc


def _make_account(
    db_session,
    business_id: str,
    *,
    opening_balance: int = 0,
    opening_balance_effective_at: datetime | None = None,
) -> FinancialAccount:
    account = FinancialAccount(
        business_id=business_id,
        name="Caisse cash",
        account_type="cash",
        currency="XOF",
        opening_balance=opening_balance,
        current_balance=opening_balance,
        opening_balance_effective_at=opening_balance_effective_at,
    )
    db_session.add(account)
    db_session.flush()
    return account


def _add_transaction(
    db_session,
    business_id: str,
    account: FinancialAccount,
    *,
    amount: int,
    occurred_at: datetime,
    tx_type: TransactionType = TransactionType.EXPENSE,
) -> Transaction:
    tx = Transaction(
        business_id=business_id,
        account_id=account.id,
        type=tx_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category="transport",
        description="Taxi",
        occurred_at=occurred_at,
    )
    db_session.add(tx)
    db_session.flush()
    return tx


def test_opening_balance_only_applies_from_its_effective_date(
    db_session, auth_context
):
    effective_at = datetime(2026, 1, 8, tzinfo=UTC)
    account = _make_account(
        db_session,
        auth_context["business_id"],
        opening_balance=10000,
        opening_balance_effective_at=effective_at,
    )
    _add_transaction(
        db_session,
        auth_context["business_id"],
        account,
        amount=1000,
        occurred_at=datetime(2026, 1, 9, tzinfo=UTC),
    )

    before_effect = compute_account_balances(
        db_session,
        auth_context["business_id"],
        as_of=effective_at - timedelta(microseconds=1),
    )[0]
    at_effect = compute_account_balances(
        db_session, auth_context["business_id"], as_of=effective_at
    )[0]
    after_transaction = compute_account_balances(
        db_session,
        auth_context["business_id"],
        as_of=datetime(2026, 1, 9, 23, tzinfo=UTC),
    )[0]

    assert before_effect[account.id] == 0
    assert at_effect[account.id] == 10000
    assert after_transaction[account.id] == 9000


def test_legacy_opening_balance_keeps_existing_historical_behavior(
    db_session, auth_context
):
    account = _make_account(
        db_session, auth_context["business_id"], opening_balance=10000
    )

    historical = compute_account_balances(
        db_session,
        auth_context["business_id"],
        as_of=datetime(2000, 1, 1, tzinfo=UTC),
    )[0]

    assert historical[account.id] == 10000


def test_all_completeness_statuses_are_reachable():
    dates = [date(2026, 1, 5) + timedelta(days=i) for i in range(7)]
    complete_account = [
        {"name": "Caisse", "expected_balance": 1000, "declared_balance": 1000}
    ]
    complete, _ = assess_completeness(
        period_dates=dates,
        transaction_count=7,
        accounts=complete_account,
        missing_days=[],
        unassigned_transaction_count=0,
    )
    partial, _ = assess_completeness(
        period_dates=dates,
        transaction_count=1,
        accounts=complete_account,
        missing_days=dates[1:],
        unassigned_transaction_count=0,
    )
    insufficient, _ = assess_completeness(
        period_dates=dates,
        transaction_count=0,
        accounts=complete_account,
        missing_days=dates,
        unassigned_transaction_count=0,
    )

    assert complete.value == "complete"
    assert partial.value == "partial"
    assert insufficient.value == "insufficient"


def test_weekly_summary_exposes_partial_status(client, auth_context, db_session):
    start, _end = week_bounds()
    today = datetime.now(UTC)
    account = _make_account(
        db_session, auth_context["business_id"], opening_balance=10000
    )
    _add_transaction(
        db_session,
        auth_context["business_id"],
        account,
        amount=1000,
        occurred_at=today,
    )
    db_session.commit()

    close = client.post(
        "/api/reconciliations",
        json={
            "account_id": account.id,
            "close_date": today.date().isoformat(),
            "declared_balance": 9000,
        },
        headers={"Idempotency-Key": "partial-week-close"},
    )
    assert close.status_code == 201, close.text

    response = client.get(
        "/api/reports/weekly-summary", params={"week_start": start.isoformat()}
    )

    assert response.status_code == 200, response.text
    assert response.json()["quality"]["status"] == "PARTIEL"


def test_possible_causes_are_cautious_for_positive_negative_and_zero_gaps():
    negative, _ = _possible_causes_and_questions(
        gap_total=-100, completeness="COMPLET", mobile_money_fee_total=0, uncategorized=0
    )
    positive, _ = _possible_causes_and_questions(
        gap_total=100, completeness="COMPLET", mobile_money_fee_total=0, uncategorized=0
    )
    zero, _ = _possible_causes_and_questions(
        gap_total=0, completeness="COMPLET", mobile_money_fee_total=0, uncategorized=0
    )
    reversed_net, reversed_questions = _possible_causes_and_questions(
        gap_total=-100,
        completeness="COMPLET",
        mobile_money_fee_total=0,
        uncategorized=0,
        has_negative_net_total=True,
    )

    # Un total net négatif est expliqué en premier, avant les causes génériques.
    assert "annulation" in reversed_net[0].lower()
    assert "antérieure" in reversed_net[0].lower()
    assert "annulée" in reversed_questions[0].lower()
    assert _has_negative_net_total(ActivityTotals(cash_sales_total=-1)) is True
    assert _has_negative_net_total(ActivityTotals(expense_total=-1)) is True
    assert _has_negative_net_total(ActivityTotals(cash_sales_total=0)) is False

    assert negative and all("peut" in cause.lower() for cause in negative)
    assert positive and all(
        any(term in cause.lower() for term in ("peut", "pourrait", "semble"))
        for cause in positive
    )
    assert any("correspond" in cause.lower() for cause in zero)
    assert any(
        term in " ".join(zero).lower()
        for term in ("ne garantit pas", "ne confirme pas", "pas nécessairement")
    )


def test_corrected_expense_recalculates_weekly_balance_and_keeps_audit(
    client, auth_context, db_session
):
    start, _end = week_bounds()
    today = datetime.now(UTC)
    account_response = client.post(
        "/api/financial-accounts",
        json={"account_type": "cash", "opening_balance": 10000},
    )
    assert account_response.status_code == 201, account_response.text
    account_id = account_response.json()["id"]

    operation = client.post(
        "/api/transactions",
        json={
            "transaction_type": "expense",
            "amount": 3000,
            "payment_method": "cash",
            "category": "transport",
            "description": "Taxi",
            "occurred_at": today.isoformat(),
        },
        headers={"Idempotency-Key": "weekly-correction-expense"},
    )
    assert operation.status_code == 201, operation.text

    close = client.post(
        "/api/reconciliations",
        json={
            "account_id": account_id,
            "close_date": today.date().isoformat(),
            "declared_balance": 7000,
        },
        headers={"Idempotency-Key": "weekly-correction-close"},
    )
    assert close.status_code == 201, close.text

    before = client.get(
        "/api/reports/weekly-summary", params={"week_start": start.isoformat()}
    )
    assert before.status_code == 200, before.text
    assert before.json()["expected_cash_total"] == 7000
    assert before.json()["gap_total"] == 0

    corrected = client.post(
        f"/api/transactions/{operation.json()['id']}/correct",
        json={
            "amount": 2000,
            "reason": "Montant initial saisi trop élevé",
        },
    )
    assert corrected.status_code == 200, corrected.text

    after = client.get(
        "/api/reports/weekly-summary", params={"week_start": start.isoformat()}
    )
    assert after.status_code == 200, after.text
    assert after.json()["expected_cash_total"] == 8000
    assert after.json()["gap_total"] == -1000
    db_session.expire_all()
    audit = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.action == "transaction.correct",
            AuditLog.resource_id == operation.json()["id"],
        )
        .one()
    )
    assert "Montant initial saisi trop élevé" in audit.metadata_json


def test_opening_balance_migration_preserves_legacy_rows(tmp_path):
    db_path = tmp_path / "legacy-account.db"
    db_url = f"sqlite:///{db_path}"
    engine = create_engine(db_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE alembic_version "
                "(version_num VARCHAR(128) NOT NULL PRIMARY KEY)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO alembic_version (version_num) "
                "VALUES ('0015_sector_and_sale_idempotency')"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE financial_accounts ("
                "id VARCHAR(36) PRIMARY KEY, opening_balance INTEGER NOT NULL, "
                "current_balance INTEGER NOT NULL, created_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO financial_accounts "
                "(id, opening_balance, current_balance, created_at) "
                "VALUES ('legacy-account', 12345, 15000, '2025-01-01 00:00:00')"
            )
        )
    engine.dispose()

    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(BACKEND_DIR)
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr

    migrated = create_engine(db_url)
    columns = {column["name"] for column in inspect(migrated).get_columns("financial_accounts")}
    assert "opening_balance_effective_at" in columns
    with migrated.connect() as connection:
        row = connection.execute(
            text(
                "SELECT opening_balance, current_balance, "
                "opening_balance_effective_at FROM financial_accounts "
                "WHERE id = 'legacy-account'"
            )
        ).one()
    assert row.opening_balance == 12345
    assert row.current_balance == 15000
    assert row.opening_balance_effective_at is None
    migrated.dispose()
