"""Lot 3 — invariants d'intégrité financière après annulation/correction.

Ces tests sont déterministes (pas de concurrence réelle) et s'exécutent sur la
base SQLite de la suite standard. Les garanties de verrouillage PostgreSQL sont
couvertes séparément par ``test_pg_financial_concurrency.py``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.enums import PendingConfirmationStatus, PaymentMethod, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import (
    confirm_pending,
    create_pending_confirmation,
)
from app.services.financial_integrity import audit_business_balances
from app.models.conversation import Conversation
from app.models.merchant import Business, User


NOW = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)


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


def _expense(client, key: str, amount: int = 1000):
    return _manual_tx(
        client,
        key,
        transaction_type="expense",
        amount=amount,
        payment_method="cash",
        category="transport",
    )


def test_correction_refused_after_cancellation_keeps_no_residual_impact(
    client, db_session, auth_context
):
    account_id = _create_account(client, "cash", 10000)
    tx = _expense(client, "lot3-cancel-then-correct")

    cancel = client.post(
        f"/api/transactions/{tx['id']}/cancel", json={"reason": "Erreur de saisie"}
    )
    assert cancel.status_code == 200, cancel.text

    response = client.post(
        f"/api/transactions/{tx['id']}/correct",
        json={"amount": 1500, "reason": "Correction après annulation"},
    )
    assert response.status_code == 409, response.text

    db_session.expire_all()
    assert db_session.get(FinancialAccount, account_id).current_balance == 10000
    original = db_session.get(Transaction, tx["id"])
    assert original.amount == 1000
    audit = audit_business_balances(db_session, auth_context["business_id"])
    assert audit.consistent is True
    assert all(difference == 0 for difference in audit.differences.values())


def test_reversal_cannot_be_corrected(client, db_session, auth_context):
    account_id = _create_account(client, "cash", 10000)
    tx = _expense(client, "lot3-correct-reversal")
    cancel = client.post(
        f"/api/transactions/{tx['id']}/cancel", json={"reason": "Annulation"}
    )
    assert cancel.status_code == 200, cancel.text
    reversal = cancel.json()

    response = client.post(
        f"/api/transactions/{reversal['id']}/correct",
        json={"amount": 1200, "reason": "Correction du reversal"},
    )
    assert response.status_code == 409, response.text

    db_session.expire_all()
    assert db_session.get(FinancialAccount, account_id).current_balance == 10000
    assert db_session.get(Transaction, reversal["id"]).amount == 1000
    audit = audit_business_balances(db_session, auth_context["business_id"])
    assert audit.consistent is True


def test_second_financial_account_of_same_type_is_rejected(client):
    _create_account(client, "cash", 1000)
    response = client.post(
        "/api/financial-accounts",
        json={"account_type": "cash", "opening_balance": 500},
    )
    assert response.status_code == 409, response.text


def test_double_confirmation_of_pending_creates_a_single_entry(db_session):
    user = User(phone_number="+22890000123", display_name="Doublon")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name="Boutique double")
    db_session.add(business)
    db_session.flush()
    conversation = Conversation(
        business_id=business.id,
        channel="whatsapp_simulated",
        channel_user_id="+22890000123",
    )
    db_session.add(conversation)
    db_session.flush()
    payload = PendingConfirmationPayload(
        source_text="vente 5000",
        operations=[
            TransactionOperationDraft(
                operation_index=1,
                transaction_type=TransactionType.CASH_SALE,
                amount=5000,
                currency="XOF",
                payment_method=PaymentMethod.CASH,
                occurred_at=NOW,
            )
        ],
    )
    pending = create_pending_confirmation(
        db_session,
        business_id=business.id,
        conversation_id=conversation.id,
        payload=payload,
        now=NOW,
    )
    db_session.commit()

    first = confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=1))
    db_session.commit()
    assert first.ok is True

    second = confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=2))
    db_session.commit()
    assert second.ok is False
    assert "déjà" in second.message

    db_session.expire_all()
    transactions = (
        db_session.query(Transaction).filter_by(business_id=business.id).all()
    )
    assert len(transactions) == 1
    assert pending.status == PendingConfirmationStatus.CONFIRMED
    assert audit_business_balances(db_session, business.id).consistent is True
