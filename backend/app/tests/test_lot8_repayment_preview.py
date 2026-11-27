from datetime import datetime, timezone

from app.models.conversation import Conversation
from app.models.enums import PaymentMethod, TransactionType
from app.models.merchant import Business, User
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import (
    build_preview_message,
    confirm_pending,
    create_pending_confirmation,
)
from app.services.message_processor import _missing_information_question


TZ = timezone.utc
NOW = datetime(2026, 11, 20, 12, 0, tzinfo=TZ)


def make_repayment(**overrides):
    data = dict(
        operation_index=1,
        transaction_type=TransactionType.CUSTOMER_REPAYMENT,
        amount=2000,
        currency="XOF",
        category="remboursement",
        payment_method=PaymentMethod.CASH,
        description="Remboursement client",
        occurred_at=NOW,
        customer_name="Kossi",
    )
    data.update(overrides)
    return TransactionOperationDraft(**data)


def test_repayment_without_customer_is_not_previewed():
    incomplete = make_repayment(customer_name=None)

    question = _missing_information_question([incomplete])
    assert question is not None
    assert "client" in question.lower()
    assert "customer_required_for_repayment" not in question

    preview = build_preview_message(PendingConfirmationPayload(source_text="test", operations=[incomplete]))
    # L'aperçu seul ne doit pas être proposé comme confirmable : le processeur
    # bascule en AWAITING_CLARIFICATION avant de construire ce message.
    assert "1. Confirmer" in preview
    assert _missing_information_question([make_repayment()]) is None


def test_confirmation_error_has_no_internal_code(db_session):
    user = User(phone_number="+22890000123", display_name="Test LOT8")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name="Biz LOT8")
    db_session.add(business)
    db_session.flush()
    conversation = Conversation(
        business_id=business.id, channel="whatsapp_simulated", channel_user_id="+22890000123"
    )
    db_session.add(conversation)
    db_session.flush()

    payload = PendingConfirmationPayload(
        source_text="Kossi a remboursé 2000", operations=[make_repayment(customer_name=None)]
    )
    pending = create_pending_confirmation(
        db_session, business_id=business.id, conversation_id=conversation.id, payload=payload, now=NOW
    )
    db_session.commit()

    result = confirm_pending(db_session, pending=pending, now=NOW)

    assert result.ok is False
    assert "customer_required_for_repayment" not in result.message
    assert "client" in result.message.lower()
