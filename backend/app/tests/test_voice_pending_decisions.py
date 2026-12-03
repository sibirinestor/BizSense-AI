"""Confirmation et annulation d'un aperçu depuis l'interface.

Ces routes réutilisent intégralement ``confirmation_service`` : les tests
vérifient l'autorisation, l'isolation, l'idempotence et la trace d'audit, pas la
règle financière (déjà couverte par les tests du service).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.audit import AuditLog
from app.models.conversation import Conversation
from app.models.enums import (
    ConversationState,
    PaymentMethod,
    PendingConfirmationStatus,
    TransactionType,
)
from app.models.finance import PendingConfirmation, Transaction
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import create_pending_confirmation
from app.services.conversation_service import get_or_create_voice_conversation
from app.tests.conftest import register_user

COOKIE_MODE = {"X-BizSense-Session-Mode": "cookie"}


def _pending(
    db,
    *,
    business_id: str,
    user_id: str,
    amount: int = 5000,
    expires_in_minutes: int = 30,
) -> PendingConfirmation:
    conversation = get_or_create_voice_conversation(
        db, business_id=business_id, user_id=user_id
    )
    payload = PendingConfirmationPayload(
        source_message_id=None,
        source_text="J'ai vendu 5 000 FCFA de riz, payée en espèces.",
        operations=[
            TransactionOperationDraft(
                operation_index=1,
                transaction_type=TransactionType.CASH_SALE,
                amount=amount,
                currency="XOF",
                category="Vente",
                payment_method=PaymentMethod.CASH,
                description="Vente de riz",
                occurred_at=datetime.now(timezone.utc),
            )
        ],
    )
    pending = create_pending_confirmation(
        db, business_id=business_id, conversation_id=conversation.id, payload=payload
    )
    pending.expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=expires_in_minutes
    )
    db.commit()
    return pending


def test_confirmation_creates_the_operation_once(client, auth_context, db_session):
    pending = _pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
    )

    response = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["status"] == "confirmed"
    assert body["conversation_state"] == "idle"
    assert len(body["transactions"]) == 1
    assert body["message"]

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 1
    conversation = db_session.get(Conversation, pending.conversation_id)
    assert conversation.state is ConversationState.IDLE
    audit = (
        db_session.query(AuditLog)
        .filter_by(action="assistant.pending.confirmed")
        .one()
    )
    assert audit.business_id == auth_context["business_id"]

    # Un second appel ne crée rien de plus.
    again = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert again.status_code == 200
    assert again.json()["ok"] is False
    assert "déjà" in again.json()["message"].lower()
    db_session.expire_all()
    assert db_session.query(Transaction).count() == 1


def test_cancellation_records_nothing(client, auth_context, db_session):
    pending = _pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
    )

    response = client.post(f"/api/pending-confirmations/{pending.id}/cancel")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["status"] == "cancelled"
    assert body["transactions"] == []

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 0
    assert (
        db_session.query(AuditLog).filter_by(action="assistant.pending.cancelled").count()
        == 1
    )

    # Confirmer après annulation ne réactive rien.
    after = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert after.status_code == 200
    assert after.json()["ok"] is False
    db_session.expire_all()
    assert db_session.query(Transaction).count() == 0


def test_expired_preview_is_refused_without_operation(client, auth_context, db_session):
    pending = _pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        expires_in_minutes=-5,
    )

    response = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert response.status_code == 200
    assert response.json()["ok"] is False
    db_session.expire_all()
    assert db_session.get(PendingConfirmation, pending.id).status is (
        PendingConfirmationStatus.EXPIRED
    )
    assert db_session.query(Transaction).count() == 0


def test_another_merchant_cannot_decide_a_preview(raw_client, auth_context, db_session):
    pending = _pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
    )
    other = register_user(raw_client, email="intruder.pending@example.com")

    for action in ("confirm", "cancel"):
        denied = raw_client.post(
            f"/api/pending-confirmations/{pending.id}/{action}",
            headers=other["headers"],
        )
        assert denied.status_code == 404, action

    db_session.expire_all()
    assert db_session.get(PendingConfirmation, pending.id).status is (
        PendingConfirmationStatus.PENDING
    )
    assert db_session.query(Transaction).count() == 0


def test_unknown_preview_returns_404(client):
    response = client.post("/api/pending-confirmations/inconnu/confirm")
    assert response.status_code == 404


def test_decisions_require_csrf_for_a_cookie_session(raw_client, db_session):
    account = register_user(raw_client, email="cookie.pending@example.com")
    pending = _pending(
        db_session,
        business_id=account["business_id"],
        user_id=account["user"]["id"],
    )
    raw_client.cookies.clear()
    login = raw_client.post(
        "/api/auth/login",
        json={"email": "cookie.pending@example.com", "password": "Password123!"},
        headers=COOKIE_MODE,
    )
    assert login.status_code == 200, login.text

    denied = raw_client.post(
        f"/api/pending-confirmations/{pending.id}/confirm", headers=COOKIE_MODE
    )
    assert denied.status_code == 403
    db_session.expire_all()
    assert db_session.query(Transaction).count() == 0

    csrf = raw_client.cookies.get("bizsense_csrf")
    allowed = raw_client.post(
        f"/api/pending-confirmations/{pending.id}/confirm",
        headers={**COOKIE_MODE, "X-CSRF-Token": csrf},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["ok"] is True
    db_session.expire_all()
    assert db_session.query(Transaction).count() == 1
