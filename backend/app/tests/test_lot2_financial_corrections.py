"""Lot 2 — corrections tracées, reversals, apports et frais Mobile Money."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.audit import AuditLog
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction, TransactionCorrection
from app.models.merchant import FinancialAccount
from app.services.financial_integrity import audit_business_balances
from app.services.weekly_summary_service import week_bounds


def _create_account(client, account_type: str, opening_balance: int = 0) -> str:
    response = client.post(
        "/api/financial-accounts",
        json={"account_type": account_type, "opening_balance": opening_balance},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _manual_tx(client, key: str, **payload):
    response = client.post(
        "/api/transactions",
        json=payload,
        headers={"Idempotency-Key": key},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def _summary(client):
    start, _end = week_bounds()
    response = client.get(
        "/api/reports/weekly-summary", params={"week_start": start.isoformat()}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_correction_keeps_single_ledger_entry_and_writes_history(
    client, db_session, auth_context
):
    account_id = _create_account(client, "cash", 10000)
    tx = _manual_tx(
        client,
        "lot2-correction-create",
        transaction_type="expense",
        amount=1000,
        payment_method="cash",
        category="transport",
        description="Taxi",
    )

    response = client.post(
        f"/api/transactions/{tx['id']}/correct",
        json={"amount": 1500, "reason": "Montant erroné"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["amount"] == 1500
    assert response.json()["status"] == "confirmed"

    history = db_session.query(TransactionCorrection).filter_by(transaction_id=tx["id"]).all()
    assert len(history) == 1
    assert history[0].reason == "Montant erroné"
    assert '"amount": 1000' in history[0].before_json
    assert '"amount": 1500' in history[0].after_json
    assert history[0].actor_user_id is not None

    txs = db_session.query(Transaction).filter_by(business_id=auth_context["business_id"]).all()
    assert len(txs) == 1
    account = db_session.get(FinancialAccount, account_id)
    assert account.current_balance == 8500
    assert audit_business_balances(db_session, auth_context["business_id"]).consistent is True


def test_correction_history_endpoint_lists_corrections(client):
    """La lecture ne doit pas confondre le schéma Pydantic et le modèle ORM."""
    _create_account(client, "cash", 10000)
    tx = _manual_tx(
        client,
        "lot2-correction-history",
        transaction_type="expense",
        amount=1000,
        payment_method="cash",
        category="transport",
        description="Taxi",
    )
    correction = client.post(
        f"/api/transactions/{tx['id']}/correct",
        json={"amount": 1500, "reason": "Montant erroné"},
    )
    assert correction.status_code == 200, correction.text

    response = client.get(f"/api/transactions/{tx['id']}/corrections")
    assert response.status_code == 200, response.text
    rows = response.json()
    assert [row["reason"] for row in rows] == ["Montant erroné"]
    assert rows[0]["transaction_id"] == tx["id"]


def test_confirmed_sale_is_cancelled_by_a_linked_reversal_and_is_idempotent(
    client, db_session, auth_context
):
    account_id = _create_account(client, "cash", 5000)
    tx = _manual_tx(
        client,
        "lot2-sale-create",
        transaction_type="cash_sale",
        amount=3000,
        payment_method="cash",
        category="vente",
    )

    first = client.post(
        f"/api/transactions/{tx['id']}/cancel",
        json={"reason": "Vente annulée par le commerçant"},
    )
    assert first.status_code == 200, first.text
    reversal = first.json()
    assert reversal["reversal_of_id"] == tx["id"]
    assert reversal["status"] == "confirmed"

    db_session.expire_all()
    original = db_session.get(Transaction, tx["id"])
    assert original.status == TransactionStatus.CONFIRMED

    second = client.post(
        f"/api/transactions/{tx['id']}/cancel",
        json={"reason": "Vente annulée par le commerçant"},
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == reversal["id"]

    reversals = (
        db_session.query(Transaction).filter_by(reversal_of_id=tx["id"]).all()
    )
    assert len(reversals) == 1
    account = db_session.get(FinancialAccount, account_id)
    assert account.current_balance == 5000
    assert audit_business_balances(db_session, auth_context["business_id"]).consistent is True

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "transaction.cancel")
        .one()
    )
    assert audit.resource_id == tx["id"]


def test_owner_contribution_increases_treasury_without_being_a_sale(
    client, db_session, auth_context
):
    account_id = _create_account(client, "cash", 2000)
    tx = _manual_tx(
        client,
        "lot2-owner-contribution",
        transaction_type="owner_contribution",
        amount=10000,
        payment_method="cash",
        category="apport propriétaire",
    )
    assert tx["type"] == "owner_contribution"

    db_session.expire_all()
    account = db_session.get(FinancialAccount, account_id)
    assert account.current_balance == 12000
    assert audit_business_balances(db_session, auth_context["business_id"]).consistent is True

    body = _summary(client)
    assert body["activity"]["owner_contribution_total"] == 10000
    assert body["activity"]["sales_total"] == 0
    assert body["activity"]["collected_sales_total"] == 0
    assert body["expected_cash_total"] == 12000

    report = client.get("/api/reconciliations/report")
    assert report.status_code == 200, report.text
    assert report.json()["expected_total"] == 12000


def test_canonical_mobile_money_fee_is_not_an_operating_expense(
    client, db_session, auth_context
):
    account_id = _create_account(client, "mobile_money", 20000)
    _manual_tx(
        client,
        "lot2-momo-fee",
        transaction_type="expense",
        amount=500,
        payment_method="mobile_money",
        category="frais_mobile_money",
        description="Frais de retrait Flooz",
    )

    db_session.expire_all()
    account = db_session.get(FinancialAccount, account_id)
    assert account.current_balance == 19500
    assert audit_business_balances(db_session, auth_context["business_id"]).consistent is True

    body = _summary(client)
    assert body["activity"]["mobile_money_fee_total"] == 500
    assert body["activity"]["expense_total"] == 0
    assert body["expected_cash_total"] == 19500


def test_reversal_neutralizes_its_original_in_weekly_activity(
    client, db_session, auth_context
):
    _create_account(client, "cash", 1000)
    tx = _manual_tx(
        client,
        "lot2-sale-for-summary",
        transaction_type="cash_sale",
        amount=4000,
        payment_method="cash",
        category="vente",
    )
    before = _summary(client)
    assert before["activity"]["cash_sales_total"] == 4000

    response = client.post(
        f"/api/transactions/{tx['id']}/cancel", json={"reason": "Erreur de vente"}
    )
    assert response.status_code == 200, response.text

    after = _summary(client)
    assert after["activity"]["cash_sales_total"] == 0
    assert after["activity"]["net_treasury_delta"] == 0
    assert after["expected_cash_total"] == 1000


def test_inter_period_reversal_keeps_reconciliation_and_summary_consistent(
    client, db_session, auth_context
):
    """Une vente de la semaine précédente annulée cette semaine reste cohérente."""
    account_id = _create_account(client, "cash", 5000)
    past = datetime.now(timezone.utc) - timedelta(days=10)
    tx = _manual_tx(
        client,
        "lot2-interperiod-sale",
        transaction_type="cash_sale",
        amount=3000,
        payment_method="cash",
        category="vente",
        occurred_at=past.isoformat(),
    )

    response = client.post(
        f"/api/transactions/{tx['id']}/cancel",
        json={"reason": "Vente de la semaine dernière annulée"},
    )
    assert response.status_code == 200, response.text

    db_session.expire_all()
    account = db_session.get(FinancialAccount, account_id)
    assert account.current_balance == 5000
    assert audit_business_balances(
        db_session, auth_context["business_id"]
    ).consistent is True

    declared = client.post(
        f"/api/financial-accounts/{account_id}/declarations",
        json={"declared_balance": 5000},
        headers={"Idempotency-Key": "lot2-interperiod-declaration"},
    )
    assert declared.status_code == 201, declared.text
    assert declared.json()["theoretical_balance"] == 5000
    assert declared.json()["difference"] == 0

    report = client.get("/api/reconciliations/report")
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["expected_total"] == 5000
    # Le total attendu reste exactement la somme des comptes.
    assert body["expected_total"] == sum(
        row["expected_balance"] for row in body["accounts"]
    )
    # Une seule journée porte des opérations : le bilan reste partiel.
    assert body["completeness_status"] == "partial"
    assert any(
        "Jour(s) sans opération" in reason for reason in body["completeness_reasons"]
    )

    summary = _summary(client)
    # Agrégat net signé : la semaine a remboursé une vente de la semaine passée.
    assert summary["activity"]["cash_sales_total"] == -3000
    assert summary["activity"]["net_treasury_delta"] == -3000
    assert summary["expected_cash_total"] == 5000
    # Le bilan explique ce total négatif au lieu de le présenter comme une vente.
    assert any("annulation" in cause.lower() for cause in summary["possible_causes"])
    assert any(
        "négative" in cause.lower() for cause in summary["possible_causes"]
    )
