"""Exposition des trois statuts de complétude dans le bilan hebdomadaire.

Les règles elles-mêmes sont testées dans ``test_financial_mvp_finalization.py``.
Ici, on vérifie que COMPLET, PARTIEL et INSUFFISANT sont réellement accessibles
via ``GET /api/reports/weekly-summary``, sans nouvelle règle métier.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount
from app.services.weekly_summary_service import week_bounds

UTC = timezone.utc


def _previous_week() -> tuple[date, date]:
    start, _ = week_bounds()
    start = start - timedelta(days=7)
    return start, start + timedelta(days=6)


def _account(
    db_session,
    business_id: str,
    *,
    opening_balance: int,
    effective_at: datetime,
) -> FinancialAccount:
    account = FinancialAccount(
        business_id=business_id,
        name="Caisse cash",
        account_type="cash",
        currency="XOF",
        opening_balance=opening_balance,
        opening_balance_effective_at=effective_at,
        current_balance=opening_balance,
    )
    db_session.add(account)
    db_session.flush()
    return account


def _expense(
    db_session,
    business_id: str,
    account: FinancialAccount,
    *,
    amount: int,
    occurred_at: datetime,
) -> Transaction:
    tx = Transaction(
        business_id=business_id,
        account_id=account.id,
        type=TransactionType.EXPENSE,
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


def _close(client, account_id: str, close_date: date, declared_balance: int, key: str):
    response = client.post(
        "/api/reconciliations",
        json={
            "account_id": account_id,
            "close_date": close_date.isoformat(),
            "declared_balance": declared_balance,
        },
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response


def _summary(client, start: date):
    response = client.get(
        "/api/reports/weekly-summary", params={"week_start": start.isoformat()}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_weekly_summary_exposes_complete_status(client, auth_context, db_session):
    start, end = _previous_week()
    account = _account(
        db_session,
        auth_context["business_id"],
        opening_balance=10000,
        effective_at=datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC),
    )
    for offset in range(7):
        _expense(
            db_session,
            auth_context["business_id"],
            account,
            amount=100,
            occurred_at=datetime.combine(
                start + timedelta(days=offset), time(hour=12), tzinfo=UTC
            ),
        )
    db_session.commit()

    _close(client, account.id, end, 10000 - 700, "complete-week-close")

    body = _summary(client, start)
    assert body["quality"]["status"] == "COMPLET"
    assert body["quality"]["missing_days"] == []
    assert body["expected_cash_total"] == 9300
    assert body["expected_cash_period_delta"] == (
        body["expected_cash_total"] - body["opening_balance_total"]
    )
    assert body["gap_total"] == 0
    # Non-régression du contrat : les champs historiques restent présents.
    for field in (
        "week_start",
        "week_end",
        "opening_balance_total",
        "collected_sales_total",
        "expenses_total",
        "declared_cash_total",
        "quality",
    ):
        assert field in body


def test_weekly_summary_exposes_partial_status(client, auth_context, db_session):
    start, end = _previous_week()
    account = _account(
        db_session,
        auth_context["business_id"],
        opening_balance=10000,
        effective_at=datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC),
    )
    _expense(
        db_session,
        auth_context["business_id"],
        account,
        amount=100,
        occurred_at=datetime.combine(start, time(hour=12), tzinfo=UTC),
    )
    db_session.commit()

    _close(client, account.id, end, 9900, "partial-week-close")

    body = _summary(client, start)
    assert body["quality"]["status"] == "PARTIEL"
    assert len(body["quality"]["missing_days"]) == 6


def test_weekly_summary_exposes_insufficient_status(client, auth_context, db_session):
    start, _end = _previous_week()
    account = _account(
        db_session,
        auth_context["business_id"],
        opening_balance=10000,
        effective_at=datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC),
    )
    db_session.commit()

    # Aucune opération confirmée sur la période.
    assert _summary(client, start)["quality"]["status"] == "INSUFFISANT"

    _expense(
        db_session,
        auth_context["business_id"],
        account,
        amount=100,
        occurred_at=datetime.combine(start, time(hour=12), tzinfo=UTC),
    )
    db_session.commit()

    # Des opérations existent, mais aucun solde réel n'a été déclaré.
    body = _summary(client, start)
    assert body["quality"]["status"] == "INSUFFISANT"
    assert body["declared_cash_total"] is None
    assert body["gap_total"] is None
