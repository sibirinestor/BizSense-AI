from datetime import datetime, timezone

import pytest

from app.models.audit import AuditLog
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount


def _setup(client, db_session, auth_context, *, amount=3000, tx_type=TransactionType.EXPENSE):
    account = client.post(
        "/api/financial-accounts",
        json={"account_type": "cash", "opening_balance": 10000},
    )
    assert account.status_code == 201, account.text
    account_id = account.json()["id"]
    tx = Transaction(
        business_id=auth_context["business_id"],
        account_id=account_id,
        type=tx_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category="transport",
        description="Taxi",
        occurred_at=datetime.now(timezone.utc),
    )
    db_session.add(tx)
    db_session.flush()
    account_row = db_session.get(FinancialAccount, account_id)
    if tx_type == TransactionType.EXPENSE:
        account_row.current_balance -= amount
    db_session.commit()
    db_session.refresh(tx)
    return account_id, tx


def test_correcting_expense_adjusts_balance_and_audits(client, db_session, auth_context):
    account_id, tx = _setup(client, db_session, auth_context)

    response = client.post(
        f"/api/transactions/{tx.id}/correct",
        json={"amount": 1500, "description": "Taxi corrigé", "reason": "Erreur de saisie"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["amount"] == 1500
    assert body["description"] == "Taxi corrigé"

    db_session.expire_all()
    account = db_session.get(FinancialAccount, account_id)
    assert account.current_balance == 8500  # 10 000 - 1 500

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "transaction.correct")
        .one()
    )
    assert audit.resource_id == tx.id
    assert audit.metadata_json
    assert "before" in audit.metadata_json
    assert "Erreur de saisie" in audit.metadata_json


def test_correcting_sale_linked_transaction_is_rejected(client, db_session, auth_context):
    account_id, _ = _setup(client, db_session, auth_context)
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"description": "Riz", "quantity": 1, "unit_price": 2500}],
            "amount_paid": 2500,
            "payment_method": "cash",
        },
    )
    assert sale.status_code == 201, sale.text
    confirmed = client.post(f"/api/sales/{sale.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    tx = db_session.query(Transaction).filter(Transaction.sale_id == sale.json()["id"]).one()

    response = client.post(
        f"/api/transactions/{tx.id}/correct",
        json={"amount": 2000, "reason": "Correction"},
    )
    assert response.status_code == 409
    assert "vente" in response.json()["detail"].lower()


def test_correction_is_isolated_between_businesses(client, raw_client, db_session, auth_context):
    _, tx = _setup(client, db_session, auth_context)
    other = raw_client.post(
        "/api/auth/register",
        json={
            "email": "correction-other@example.com",
            "password": "Password123!",
            "business_name": "Autre",
            "accept_terms": True,
        },
    ).json()
    raw_client.post("/api/auth/verify", json={"token": other["verification_token"]})
    headers = {"Authorization": f"Bearer {other['access_token']}"}

    response = raw_client.post(
        f"/api/transactions/{tx.id}/correct",
        json={"amount": 1000, "reason": "Tentative"},
        headers=headers,
    )
    assert response.status_code == 404

    db_session.expire_all()
    assert db_session.get(Transaction, tx.id).amount == 3000


def test_correction_requires_reason_and_rejects_noop(client, db_session, auth_context):
    _, tx = _setup(client, db_session, auth_context)

    missing_reason = client.post(
        f"/api/transactions/{tx.id}/correct", json={"amount": 2000}
    )
    assert missing_reason.status_code == 422

    noop = client.post(
        f"/api/transactions/{tx.id}/correct",
        json={"amount": 3000, "reason": "Rien à changer"},
    )
    assert noop.status_code == 400
    assert "Aucune modification" in noop.json()["detail"]


def test_correcting_transfer_moves_both_accounts(client, db_session, auth_context):
    cash = client.post(
        "/api/financial-accounts",
        json={"account_type": "cash", "opening_balance": 10000},
    )
    assert cash.status_code == 201, cash.text
    cash_id = cash.json()["id"]
    cash_row = db_session.get(FinancialAccount, cash_id)
    cash_row.current_balance = 9000  # transfert de 1 000 déjà appliqué

    mobile = client.post(
        "/api/financial-accounts",
        json={"account_type": "mobile_money", "opening_balance": 1000},
    )
    assert mobile.status_code == 201, mobile.text
    tx = Transaction(
        business_id=auth_context["business_id"],
        account_id=cash_id,
        counter_account_id=mobile.json()["id"],
        type=TransactionType.INTERNAL_TRANSFER,
        status=TransactionStatus.CONFIRMED,
        amount=1000,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        description="Transfert",
        occurred_at=datetime.now(timezone.utc),
    )
    db_session.add(tx)
    db_session.commit()

    response = client.post(
        f"/api/transactions/{tx.id}/correct",
        json={"amount": 1500, "reason": "Montant erroné"},
    )
    assert response.status_code == 200, response.text

    db_session.expire_all()
    assert db_session.get(FinancialAccount, cash_id).current_balance == 8500
    assert db_session.get(FinancialAccount, mobile.json()["id"]).current_balance == 1500
