import json
from datetime import datetime, timedelta, timezone

import pytest

from app.models.enums import ConversationState, PaymentMethod, PendingConfirmationStatus, TransactionStatus, TransactionType
from app.models.finance import PendingConfirmation, Transaction
from app.models.merchant import Business, User
from app.models.conversation import Conversation
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import (
    apply_correction,
    build_preview_message,
    cancel_pending,
    confirm_pending,
    create_pending_confirmation,
    get_active_pending_confirmation,
)


TZ = timezone.utc
NOW = datetime(2026, 4, 10, 12, 0, tzinfo=TZ)


def make_business(db):
    user = User(phone_number="+22890000099", display_name="Test")
    db.add(user)
    db.flush()
    business = Business(owner_user_id=user.id, name="Biz")
    db.add(business)
    db.flush()
    conv = Conversation(business_id=business.id, channel="whatsapp_simulated", channel_user_id="+22890000099")
    db.add(conv)
    db.flush()
    db.commit()
    return business, conv


def make_payload(**op_kwargs):
    base = dict(
        operation_index=1,
        transaction_type=TransactionType.CASH_SALE,
        amount=25000,
        currency="XOF",
        category="vente",
        payment_method=PaymentMethod.CASH,
        description="Vente cash",
        occurred_at=NOW,
    )
    base.update(op_kwargs)
    op = TransactionOperationDraft(**base)
    return PendingConfirmationPayload(source_text="test", operations=[op])


def test_create_pending_and_preview(db_session):
    business, conv = make_business(db_session)
    payload = make_payload()
    pending = create_pending_confirmation(db_session, business_id=business.id, conversation_id=conv.id, payload=payload, now=NOW)
    db_session.commit()

    assert pending.status == PendingConfirmationStatus.PENDING
    assert pending.expires_at is not None
    preview = build_preview_message(payload)
    assert "Voici l'aperçu" in preview
    assert "25 000 FCFA" in preview
    assert "1. Confirmer" in preview


def test_confirm_creates_transaction(db_session):
    business, conv = make_business(db_session)
    payload = make_payload()
    pending = create_pending_confirmation(db_session, business_id=business.id, conversation_id=conv.id, payload=payload, now=NOW)
    db_session.commit()

    result = confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=1))
    db_session.commit()

    assert result.ok is True
    assert result.new_state == ConversationState.IDLE
    assert len(result.transactions) == 1
    tx = result.transactions[0]
    assert tx.status == TransactionStatus.CONFIRMED
    assert tx.amount == 25000
    assert tx.type == TransactionType.CASH_SALE
    assert db_session.query(Transaction).count() == 1
    assert pending.status == PendingConfirmationStatus.CONFIRMED


def test_cancel_creates_no_transaction(db_session):
    business, conv = make_business(db_session)
    payload = make_payload()
    pending = create_pending_confirmation(db_session, business_id=business.id, conversation_id=conv.id, payload=payload, now=NOW)
    db_session.commit()

    result = cancel_pending(db_session, pending=pending, now=NOW + timedelta(minutes=1))
    db_session.commit()

    assert result.ok is True
    assert result.new_state == ConversationState.IDLE
    assert db_session.query(Transaction).count() == 0
    assert pending.status == PendingConfirmationStatus.CANCELLED


def test_correction_updates_preview(db_session):
    business, conv = make_business(db_session)
    payload = make_payload()
    pending = create_pending_confirmation(db_session, business_id=business.id, conversation_id=conv.id, payload=payload, now=NOW)
    db_session.commit()

    result = apply_correction(db_session, pending=pending, text="montant 30000", now=NOW + timedelta(minutes=1))
    db_session.commit()

    assert result.ok is True
    assert result.new_state == ConversationState.AWAITING_TRANSACTION_CONFIRMATION
    updated = PendingConfirmationPayload.model_validate(json.loads(pending.payload))
    assert updated.operations[0].amount == 30000
    assert "30 000 FCFA" in (pending.confirmation_prompt or "")


def test_repeated_confirmation_no_duplicate(db_session):
    business, conv = make_business(db_session)
    payload = make_payload()
    pending = create_pending_confirmation(db_session, business_id=business.id, conversation_id=conv.id, payload=payload, now=NOW)
    db_session.commit()

    first = confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=1))
    db_session.commit()
    second = confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=2))
    db_session.commit()

    assert first.ok is True
    assert second.ok is False
    assert db_session.query(Transaction).count() == 1


def test_expired_confirmation_not_active(db_session):
    business, conv = make_business(db_session)
    payload = make_payload()
    pending = create_pending_confirmation(db_session, business_id=business.id, conversation_id=conv.id, payload=payload, now=NOW)
    db_session.commit()

    active = get_active_pending_confirmation(db_session, conv.id, now=NOW + timedelta(hours=2))
    db_session.commit()
    assert active is None
    refreshed = db_session.get(PendingConfirmation, pending.id)
    assert refreshed.status == PendingConfirmationStatus.EXPIRED


def test_db_failure_during_confirmation_rolls_back(db_session, monkeypatch):
    business, conv = make_business(db_session)
    payload = PendingConfirmationPayload(
        source_text="test",
        operations=[
            TransactionOperationDraft(
                operation_index=1,
                transaction_type=TransactionType.CASH_SALE,
                amount=10000,
                currency="XOF",
                category="vente",
                payment_method=PaymentMethod.CASH,
                description="Vente 1",
                occurred_at=NOW,
            ),
            TransactionOperationDraft(
                operation_index=2,
                transaction_type=TransactionType.EXPENSE,
                amount=2000,
                currency="XOF",
                category="transport",
                payment_method=PaymentMethod.CASH,
                description="Transport",
                occurred_at=NOW,
            ),
        ],
    )
    pending = create_pending_confirmation(db_session, business_id=business.id, conversation_id=conv.id, payload=payload, now=NOW)
    db_session.commit()

    original_apply = __import__("app.services.confirmation_service", fromlist=["apply_operation_to_accounts"]).apply_operation_to_accounts
    calls = {"n": 0}

    def failing_apply(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("simulated db failure")
        return original_apply(*args, **kwargs)

    monkeypatch.setattr("app.services.confirmation_service.apply_operation_to_accounts", failing_apply)

    with pytest.raises(RuntimeError):
        confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=1))
    db_session.rollback()

    assert db_session.query(Transaction).count() == 0
    refreshed = db_session.get(PendingConfirmation, pending.id)
    assert refreshed.status == PendingConfirmationStatus.PENDING


def test_apply_correction_locks_pending_row(db_session, monkeypatch):
    # Lot A : la correction mute le payload du pending ; elle doit prendre le
    # même verrou ligne que confirm/cancel, sinon correction et confirmation
    # concurrentes peuvent s'écraser silencieusement.
    import app.services.confirmation_service as cs

    business, conv = make_business(db_session)
    pending = create_pending_confirmation(
        db_session, business_id=business.id, conversation_id=conv.id,
        payload=make_payload(), now=NOW,
    )
    db_session.commit()

    calls: list[str] = []
    original = cs.lock_instance

    def spy(db, instance):
        calls.append(instance.id)
        return original(db, instance)

    monkeypatch.setattr(cs, "lock_instance", spy)
    result = apply_correction(
        db_session, pending=pending, text="montant 30000",
        now=NOW + timedelta(minutes=1),
    )
    db_session.commit()
    assert result.ok is True
    assert calls == [pending.id]
