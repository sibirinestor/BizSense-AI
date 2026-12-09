"""Corpus finalisation — corrections (20 cas) + garde-fous « rien sans confirmation »."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models.enums import PaymentMethod, TransactionType
from app.models.conversation import Conversation
from app.models.finance import Transaction
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import (
    apply_correction,
    create_pending_confirmation,
    load_payload,
)

CORPUS_DIR = Path(__file__).parent / "corpus" / "ai_finalization"
CASES = json.loads((CORPUS_DIR / "corrections.json").read_text(encoding="utf-8"))["cases"]


def _base_op(index: int) -> TransactionOperationDraft:
    return TransactionOperationDraft(
        operation_index=index,
        transaction_type=TransactionType.CASH_SALE,
        amount=25000,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category="vente",
        description=f"Opération {index}",
        occurred_at=datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc),
        customer_name="Ancien" if index == 1 else None,
    )


def _pending(db, business_id: str, case_id: str):
    conversation = Conversation(
        business_id=business_id,
        channel="test",
        channel_user_id=f"corpus-{case_id}",
    )
    db.add(conversation)
    db.flush()
    payload = PendingConfirmationPayload(
        source_text="corpus",
        operations=[_base_op(1), _base_op(2)],
    )
    return create_pending_confirmation(
        db,
        business_id=business_id,
        conversation_id=conversation.id,
        payload=payload,
    )


def _snapshot(op):
    return {
        "amount": op.amount,
        "category": op.category,
        "type": op.transaction_type,
        "payment": op.payment_method,
        "customer": op.customer_name,
    }


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_corrections_corpus(case, auth_context, db_session):
    business_id = auth_context["business_id"]
    pending = _pending(db_session, business_id, case["id"])
    before = [_snapshot(op) for op in load_payload(pending).operations]
    tx_count_before = db_session.execute(
        select(Transaction).where(Transaction.business_id == business_id)
    ).all()

    result = apply_correction(db_session, pending=pending, text=case["correction"])

    tx_count_after = db_session.execute(
        select(Transaction).where(Transaction.business_id == business_id)
    ).all()
    # Aucune écriture financière : une correction ne modifie que l'aperçu.
    assert len(tx_count_after) == len(tx_count_before)

    after = load_payload(pending).operations
    expect = case["expect"]
    target = after[case["op"] - 1]

    if expect.get("ok") is False:
        assert result.ok is False
        for index, op in enumerate(after):
            assert _snapshot(op) == before[index]
        return

    assert result.ok is True, result.message
    if "amount" in expect:
        assert target.amount == expect["amount"]
    if "category" in expect:
        assert (target.category or "").lower() == expect["category"].lower()
    if "type" in expect:
        assert target.transaction_type.value == expect["type"]
    if "payment" in expect:
        assert target.payment_method.value == expect["payment"]
    if "customer" in expect:
        assert (target.customer_name or "").lower() == expect["customer"].lower()

    # Une correction ne touche que l'opération visée : l'autre reste intacte.
    other_index = 1 if case["op"] - 1 != 0 else 1
    other_pos = 0 if case["op"] - 1 != 0 else 1
    _ = other_index
    for pos in range(len(after)):
        if pos != case["op"] - 1:
            assert _snapshot(after[pos]) == before[pos], f"opération {pos + 1} modifiée"
    _ = other_pos
