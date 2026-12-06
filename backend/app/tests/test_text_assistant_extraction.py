from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.models.enums import (
    ConversationState,
    PaymentMethod,
    PendingConfirmationStatus,
    TransactionType,
)
from app.models.finance import PendingConfirmation, Transaction
from app.models.sales import Sale, SaleLine
from app.schemas.sale_extraction import SaleDraftLine, SaleDraftPayload
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import create_pending_confirmation
from app.services.conversation_service import (
    get_or_create_voice_conversation,
    get_or_create_web_text_conversation,
)
from app.services.sale_conversation_service import create_sale_pending_confirmation
from app.services.db_locking import lock_instance
from app.tests.conftest import register_user


def _tx_pending(db, *, business_id: str, user_id: str, amount: int = 5000, payment_method=PaymentMethod.UNKNOWN):
    conversation = get_or_create_web_text_conversation(db, business_id=business_id, user_id=user_id)
    payload = PendingConfirmationPayload(
        source_message_id=None,
        source_text="vente test",
        operations=[
            TransactionOperationDraft(
                operation_index=1,
                transaction_type=TransactionType.CASH_SALE,
                amount=amount,
                currency="XOF",
                category="Vente",
                payment_method=payment_method,
                description="Vente test",
                occurred_at=datetime.now(timezone.utc),
                needs_clarification=payment_method == PaymentMethod.UNKNOWN,
                clarification_question=(
                    "Cette vente a été encaissée en cash ou en mobile money ?"
                    if payment_method == PaymentMethod.UNKNOWN
                    else None
                ),
            )
        ],
    )
    pending = create_pending_confirmation(
        db, business_id=business_id, conversation_id=conversation.id, payload=payload
    )
    pending.expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    db.commit()
    db.refresh(pending)
    return pending


def _sale_pending(db, *, business_id: str, user_id: str):
    conversation = get_or_create_web_text_conversation(db, business_id=business_id, user_id=user_id)
    payload = SaleDraftPayload(
        source_message_id=None,
        source_text="2 pagnes a 5000 l'unite, cash, client Ama",
        sale_date=datetime.now(timezone.utc),
        lines=[
            SaleDraftLine(
                description="Pagne",
                quantity=Decimal("2"),
                unit="pièce",
                unit_price=5000,
                price_ambiguous=False,
                catalog_status="free",
                price_source="merchant",
            ),
            SaleDraftLine(
                description="Savon",
                quantity=Decimal("1"),
                unit="pièce",
                unit_price=1000,
                price_ambiguous=False,
                catalog_status="free",
                price_source="merchant",
            ),
        ],
        customer_name="Ama",
        amount_paid=11000,
        paid_in_full=True,
        payment_method="cash",
        questions=[],
    )
    pending = create_sale_pending_confirmation(
        db,
        business_id=business_id,
        conversation_id=conversation.id,
        payload=payload,
        now=datetime.now(timezone.utc),
    )
    db.commit()
    db.refresh(pending)
    return pending


def test_text_turn_creates_pending_and_returns_extraction(client, auth_context):
    resp = client.post(
        "/api/assistant/text/turn",
        json={"text": "j'ai vendu 5000f de riz"},
        headers={"Idempotency-Key": "text-turn-12345"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["pending_confirmation_id"]
    assert body["pending_kind"] == "transaction_preview"
    assert body["extraction"]["target_form"] == "transaction_modal"
    assert body["extraction"]["operations"][0]["amount"] == 5000
    assert body["requires_clarification"] is True


def test_patch_transaction_updates_fields_and_allows_confirm(client, auth_context, db_session):
    pending = _tx_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
    )

    patch = client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={"operations": [{"operation_index": 1, "amount": 7000, "category": "Riz", "payment_method": "cash"}]},
    )
    assert patch.status_code == 200, patch.text
    patched = patch.json()
    op = patched["payload"]["operations"][0]
    assert op["amount"] == 7000
    assert op["category"] == "Riz"
    assert op["payment_method"] == "cash"
    assert patched["updated_at"]

    confirm = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert confirm.status_code == 200, confirm.text
    body = confirm.json()
    assert body["ok"] is True
    assert body["status"] == "confirmed"
    assert body["transactions"][0]["amount"] == 7000

    db_session.expire_all()
    tx = db_session.query(Transaction).one()
    assert tx.amount == 7000
    assert tx.category == "Riz"


def test_patch_rejects_stale_expected_updated_at(client, auth_context, db_session):
    pending = _tx_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        payment_method=PaymentMethod.CASH,
    )
    original_updated_at = pending.updated_at.isoformat()

    first = client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={
            "expected_updated_at": original_updated_at,
            "operations": [{"operation_index": 1, "amount": 6000, "payment_method": "cash"}],
        },
    )
    assert first.status_code == 200, first.text

    stale = client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={
            "expected_updated_at": original_updated_at,
            "operations": [{"operation_index": 1, "amount": 9000, "payment_method": "cash"}],
        },
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["detail"] == "pending_conflict"

    db_session.expire_all()
    stored = db_session.get(PendingConfirmation, pending.id)
    payload = __import__("json").loads(stored.payload)
    assert payload["operations"][0]["amount"] == 6000


def test_patch_confirm_cancel_state_conflicts(client, auth_context, db_session):
    pending = _tx_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        payment_method=PaymentMethod.CASH,
    )

    cancel = client.post(f"/api/pending-confirmations/{pending.id}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["ok"] is True

    patch = client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={"operations": [{"operation_index": 1, "amount": 8000, "payment_method": "cash"}]},
    )
    assert patch.status_code == 409, patch.text

    confirm = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert confirm.status_code == 200
    assert confirm.json()["ok"] is False


def test_confirm_rejects_incomplete_draft(client, auth_context, db_session):
    pending = _tx_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        payment_method=PaymentMethod.UNKNOWN,
    )

    confirm = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert confirm.status_code == 200
    body = confirm.json()
    assert body["ok"] is False
    assert body["status"] == "pending"
    assert "préciser" in body["message"].lower() or "cash" in body["message"].lower()

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 0


def test_patch_rejects_expired_pending(client, auth_context, db_session):
    pending = _tx_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        payment_method=PaymentMethod.CASH,
    )
    pending.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    patch = client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={"operations": [{"operation_index": 1, "amount": 8000, "payment_method": "cash"}]},
    )
    assert patch.status_code == 409, patch.text

    db_session.expire_all()
    stored = db_session.get(PendingConfirmation, pending.id)
    assert stored.status == PendingConfirmationStatus.EXPIRED


def test_pending_is_isolated_between_businesses(raw_client, db_session):
    owner = register_user(
        raw_client, email="owner@example.com", display_name="Owner", business_name="Boutique A"
    )
    other = register_user(
        raw_client, email="other@example.com", display_name="Other", business_name="Boutique B"
    )
    pending = _tx_pending(
        db_session, business_id=owner["business_id"], user_id=owner["user"]["id"], payment_method=PaymentMethod.CASH
    )

    resp = raw_client.get(
        f"/api/pending-confirmations/{pending.id}",
        headers=other["headers"],
    )
    assert resp.status_code == 404

    patch = raw_client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={"operations": [{"operation_index": 1, "amount": 9000, "payment_method": "cash"}]},
        headers=other["headers"],
    )
    assert patch.status_code == 404

    confirm = raw_client.post(
        f"/api/pending-confirmations/{pending.id}/confirm",
        headers=other["headers"],
    )
    assert confirm.status_code == 404

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 0


def test_patch_sale_lines_preserves_other_lines_and_recalculates_total(client, auth_context, db_session):
    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
    )

    before = client.get(f"/api/pending-confirmations/{pending.id}")
    assert before.status_code == 200
    assert before.json()["updated_at"]

    patch = client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={
            "expected_updated_at": before.json()["updated_at"],
            "operations": [
                {
                    "operation_index": 1,
                    "lines": [
                        {
                            "line_index": 1,
                            "description": "Pagne wax",
                            "quantity": "3",
                            "unit_price": 4000,
                        }
                    ],
                }
            ],
        },
    )
    assert patch.status_code == 200, patch.text
    patched_payload = patch.json()["payload"]
    lines = patched_payload["lines"]
    assert lines[0]["description"] == "Pagne wax"
    assert Decimal(str(lines[0]["quantity"])) == Decimal("3")
    assert lines[0]["unit_price"] == 4000
    # Other line preserved.
    assert lines[1]["description"] == "Savon"
    assert Decimal(str(lines[1]["quantity"])) == Decimal("1")
    assert lines[1]["unit_price"] == 1000

    # No sale row before confirmation.
    db_session.expire_all()
    assert db_session.query(Sale).count() == 0
    assert db_session.query(SaleLine).count() == 0

    confirm = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert confirm.status_code == 200, confirm.text
    body = confirm.json()
    assert body["ok"] is True
    assert body["status"] == "confirmed"
    assert body["sale_id"]

    db_session.expire_all()
    sale = db_session.query(Sale).one()
    assert sale.total_amount == 13000  # 3*4000 + 1*1000
    lines_db = db_session.query(SaleLine).order_by(SaleLine.created_at.asc()).all()
    assert len(lines_db) == 2
    assert lines_db[0].description == "Pagne wax"
    assert lines_db[0].line_total == 12000
    assert lines_db[1].description == "Savon"
    assert lines_db[1].line_total == 1000


def test_patch_sale_lines_rejects_invalid_values(client, auth_context, db_session):
    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
    )

    bad_quantity = client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={"operations": [{"operation_index": 1, "lines": [{"line_index": 1, "quantity": "0"}]}]},
    )
    assert bad_quantity.status_code in (400, 422), bad_quantity.text

    bad_price = client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={"operations": [{"operation_index": 1, "lines": [{"line_index": 1, "unit_price": -1}]}]},
    )
    assert bad_price.status_code in (400, 422), bad_price.text

    db_session.expire_all()
    stored = db_session.get(PendingConfirmation, pending.id)
    payload = __import__("json").loads(stored.payload)
    assert payload["lines"][0]["description"] == "Pagne"
    assert payload["lines"][0]["unit_price"] == 5000
    assert db_session.query(Sale).count() == 0


def test_sale_extraction_exposes_date_payment_and_customer():
    """Le formulaire reçoit la date et le moyen de paiement de l'aperçu de vente.

    Sans ces champs, il retombait sur la date du jour et sur « espèces », ce qui
    faisait croire que la vente n'avait pas été comprise.
    """

    import json
    from types import SimpleNamespace

    from app.api.routes.assistant_text import _build_extraction

    pending = SimpleNamespace(
        id="pending-sale-1",
        kind="sale_preview",
        status=PendingConfirmationStatus.PENDING,
        created_at=datetime.now(timezone.utc),
        expires_at=None,
        payload=json.dumps(
            {
                "sale_date": "2026-12-04T15:00:00+00:00",
                "payment_method": "mobile_money",
                "customer_name": "Kossi",
                "lines": [
                    {
                        "description": "Riz local",
                        "quantity": "2",
                        "unit_price": 2500,
                        "line_total_hint": None,
                    }
                ],
            }
        ),
    )

    extraction = _build_extraction(pending=pending, text="2 riz à 2500", channel="web_text")

    assert extraction is not None
    assert extraction["target_form"] == "sale_review"
    assert extraction["intent"] == "record_sale"
    assert extraction["sale_date"] == "2026-12-04T15:00:00+00:00"
    assert extraction["payment_method"] == "mobile_money"
    assert extraction["customer_name"] == "Kossi"
    assert extraction["operations"][0]["unit_price"] == 2500


def test_patch_sale_line_total_hint_then_confirm(client, auth_context, db_session):
    """Le formulaire envoie un total de ligne ; la confirmation doit l'accepter.

    C'est exactement le payload produit par le champ Montant du formulaire de
    vente : une quantité et un total, sans prix unitaire explicite.
    """

    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
    )

    patch = client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json={
            "operations": [
                {
                    "operation_index": 1,
                    "payment_method": "cash",
                    "customer_name": "Ama",
                    "lines": [
                        {
                            "line_index": 1,
                            "description": "Pagne",
                            "quantity": "2",
                            "line_total_hint": 5000,
                        }
                    ],
                }
            ]
        },
    )
    assert patch.status_code == 200, patch.text
    patched = patch.json()["payload"]["lines"][0]
    assert patched["unit_price"] == 2500
    assert patched["line_total_hint"] is None

    confirm = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert confirm.status_code == 200, confirm.text
    body = confirm.json()
    assert body["ok"] is True
    assert body["sale_id"]

    db_session.expire_all()
    sale = db_session.query(Sale).one()
    # 2 × 2500 pour le pagne + 1 × 1000 pour le savon conservé.
    assert sale.total_amount == 6000


def test_meaningless_transcript_does_not_pollute_pending(client, auth_context, db_session):
    """« ... » n'est pas une réponse : l'aperçu doit rester intact.

    C'est le symptôme observé en vocal : chaque tour ajoutait
    « Précision: ... » à la description et relançait la même question.
    """

    import json

    from app.models.conversation import Conversation
    from app.services.conversation_service import set_conversation_state

    pending = _tx_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        payment_method=PaymentMethod.UNKNOWN,
    )
    conversation = db_session.get(Conversation, pending.conversation_id)
    set_conversation_state(db_session, conversation, ConversationState.AWAITING_CLARIFICATION)
    db_session.commit()
    before = json.loads(pending.payload)["operations"][0]["description"]

    response = client.post("/api/assistant/text/turn", json={"text": "..."})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pending_confirmation_id"] == pending.id
    assert "entendu" in body["reply"].lower()

    db_session.expire_all()
    stored = db_session.get(PendingConfirmation, pending.id)
    payload = json.loads(stored.payload)
    assert "Précision" not in payload["operations"][0]["description"]
    assert payload["operations"][0]["description"] == before
