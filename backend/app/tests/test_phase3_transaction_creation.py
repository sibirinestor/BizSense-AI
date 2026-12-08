"""Création manuelle d'opérations via POST /api/transactions.

Vérifie l'écriture atomique (transaction + solde + audit), l'idempotence,
les garde-fous de validation et l'isolation entre commerces.
"""

from __future__ import annotations

from app.models.audit import AuditLog
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount
from app.services.financial_integrity import audit_business_balances
from app.tests.conftest import register_user


def _create(
    client,
    business_id: str,
    *,
    key: str = "idem-key-0001",
    tx_type: str = "cash_sale",
    amount: int = 5000,
    **extra,
):
    payload = {"transaction_type": tx_type, "amount": amount, **extra}
    return client.post(
        f"/api/transactions?business_id={business_id}",
        json=payload,
        headers={"Idempotency-Key": key},
    )


def test_create_cash_sale_updates_balance_and_audit(client, db_session, auth_context):
    response = _create(
        client,
        auth_context["business_id"],
        amount=5000,
        payment_method="cash",
        category="vente",
        description="Vente comptoir",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["type"] == "cash_sale"
    assert body["status"] == "confirmed"
    assert body["amount"] == 5000
    assert body["account_id"]

    db_session.expire_all()
    account = db_session.get(FinancialAccount, body["account_id"])
    assert account is not None
    assert account.current_balance == 5000

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "transaction.create")
        .one()
    )
    assert audit.resource_id == body["id"]
    assert audit.business_id == auth_context["business_id"]
    assert "5000" in audit.metadata_json

    assert audit_business_balances(db_session, auth_context["business_id"]).consistent


def test_idempotent_replay_returns_existing_without_double_counting(
    client, db_session, auth_context
):
    first = _create(
        client,
        auth_context["business_id"],
        key="same-key-0001",
        amount=5000,
        payment_method="cash",
    )
    second = _create(
        client,
        auth_context["business_id"],
        key="same-key-0001",
        amount=5000,
        payment_method="cash",
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 200, second.text
    assert first.json()["id"] == second.json()["id"]

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 1
    account = db_session.get(FinancialAccount, first.json()["account_id"])
    assert account.current_balance == 5000


def test_reusing_key_for_another_amount_is_rejected(client, db_session, auth_context):
    first = _create(
        client,
        auth_context["business_id"],
        key="conflict-key-01",
        amount=5000,
        payment_method="cash",
    )
    assert first.status_code == 201, first.text

    conflict = _create(
        client,
        auth_context["business_id"],
        key="conflict-key-01",
        amount=6000,
        payment_method="cash",
    )
    assert conflict.status_code == 409
    assert "idempotence" in conflict.json()["detail"].lower()

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 1


def test_expense_decreases_existing_cash_account(client, db_session, auth_context):
    account = client.post(
        "/api/financial-accounts",
        json={"account_type": "cash", "opening_balance": 10000},
    )
    assert account.status_code == 201, account.text
    account_id = account.json()["id"]

    response = _create(
        client,
        auth_context["business_id"],
        key="expense-key-001",
        tx_type="expense",
        amount=2500,
        payment_method="cash",
        category="transport",
        description="Taxi",
    )
    assert response.status_code == 201, response.text

    db_session.expire_all()
    stored = db_session.get(FinancialAccount, account_id)
    assert stored.current_balance == 7500
    assert audit_business_balances(db_session, auth_context["business_id"]).consistent


def test_internal_transfer_moves_money_between_accounts(
    client, db_session, auth_context
):
    response = _create(
        client,
        auth_context["business_id"],
        key="transfer-key-01",
        tx_type="internal_transfer",
        amount=3000,
        source_account="cash",
        destination_account="mobile_money",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["account_id"]
    assert body["counter_account_id"]
    assert body["account_id"] != body["counter_account_id"]

    db_session.expire_all()
    source = db_session.get(FinancialAccount, body["account_id"])
    destination = db_session.get(FinancialAccount, body["counter_account_id"])
    assert source.current_balance == -3000
    assert destination.current_balance == 3000
    assert audit_business_balances(db_session, auth_context["business_id"]).consistent


def test_validation_rejects_invalid_operations(client, auth_context):
    business_id = auth_context["business_id"]

    zero = _create(client, business_id, key="invalid-key-01", amount=0)
    assert zero.status_code == 422

    missing_method = _create(
        client,
        business_id,
        key="invalid-key-02",
        tx_type="expense",
        amount=1000,
    )
    assert missing_method.status_code == 422
    assert "paiement" in missing_method.json()["detail"].lower()

    dedicated_flow = _create(
        client,
        business_id,
        key="invalid-key-03",
        tx_type="credit_sale",
        amount=1000,
    )
    assert dedicated_flow.status_code == 422
    assert "flux dédié" in dedicated_flow.text.lower()

    transfer_without_direction = _create(
        client,
        business_id,
        key="invalid-key-04",
        tx_type="internal_transfer",
        amount=1000,
    )
    assert transfer_without_direction.status_code == 422

    no_header = client.post(
        f"/api/transactions?business_id={business_id}",
        json={"transaction_type": "cash_sale", "amount": 1000, "payment_method": "cash"},
    )
    assert no_header.status_code == 422


def test_created_transaction_can_be_corrected_then_cancelled(
    client, db_session, auth_context
):
    created = _create(
        client,
        auth_context["business_id"],
        key="lifecycle-key-01",
        amount=5000,
        payment_method="cash",
        description="Vente à corriger",
    )
    assert created.status_code == 201, created.text
    tx_id = created.json()["id"]

    corrected = client.post(
        f"/api/transactions/{tx_id}/correct",
        json={"amount": 4000, "reason": "Montant saisi trop élevé"},
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["amount"] == 4000

    db_session.expire_all()
    account = db_session.get(FinancialAccount, created.json()["account_id"])
    assert account.current_balance == 4000

    cancelled = client.post(
        f"/api/transactions/{tx_id}/cancel",
        json={"reason": "Opération annulée après vérification"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "confirmed"
    assert cancelled.json()["reversal_of_id"] == tx_id

    db_session.expire_all()
    account = db_session.get(FinancialAccount, created.json()["account_id"])
    assert account.current_balance == 0
    actions = {
        row.action
        for row in db_session.query(AuditLog)
        .filter(AuditLog.resource_id == tx_id)
        .all()
    }
    assert {"transaction.create", "transaction.correct", "transaction.cancel"} <= actions


def test_cannot_create_for_another_business(client, db_session, auth_context):
    other = register_user(client, email="other-owner@example.com")
    response = client.post(
        f"/api/transactions?business_id={auth_context['business_id']}",
        json={
            "transaction_type": "cash_sale",
            "amount": 5000,
            "payment_method": "cash",
        },
        headers={
            **other["headers"],
            "Idempotency-Key": "cross-owner-key-01",
        },
    )
    assert response.status_code == 404

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 0


def test_list_transactions_filters_by_occurred_range(client, auth_context):
    first = _create(
        client,
        auth_context["business_id"],
        key="range-key-0001",
        amount=5000,
        payment_method="cash",
        occurred_at="2026-11-10T10:00:00Z",
    )
    assert first.status_code == 201, first.text
    second = _create(
        client,
        auth_context["business_id"],
        key="range-key-0002",
        amount=7000,
        payment_method="cash",
        occurred_at="2026-11-20T10:00:00Z",
    )
    assert second.status_code == 201, second.text

    response = client.get(
        f"/api/transactions?business_id={auth_context['business_id']}"
        "&occurred_from=2026-11-09&occurred_to=2026-11-15"
    )
    assert response.status_code == 200, response.text
    rows = response.json()
    assert len(rows) == 1
    assert rows[0]["amount"] == 5000
