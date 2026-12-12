"""Intelligence mission10 branchée sur le canal vocal web.

Ces tests couvrent les douze scénarios de la mission d'intégration :
conseil métier, analyse des ventes et des dépenses, comparaison de périodes,
relances contextuelles, question ambiguë, isolation entre commerces, absence
de données, panne du service d'intelligence, confirmation/annulation d'une
opération et étanchéité entre canaux.

Aucun fournisseur payant n'est appelé : les tests utilisent la base SQLite
isolée et les doubles déjà fournis par ``test_voice_channel``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import app.services.message_processor as message_processor
from app.models.conversation import Conversation
from app.models.enums import (
    ConversationState,
    PaymentMethod,
    PendingConfirmationStatus,
    TransactionStatus,
    TransactionType,
)
from app.models.finance import PendingConfirmation, Transaction
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import create_pending_confirmation
from app.tests.conftest import register_user
from app.tests.test_voice_channel import (  # noqa: F401 - fixture réutilisée
    _reply_matches_messages,
    post_turn,
    voice,
)


def _seed_transaction(
    db,
    business_id: str,
    *,
    tx_type: TransactionType = TransactionType.CASH_SALE,
    amount: int,
    occurred_at: datetime | None = None,
    category: str = "test",
) -> Transaction:
    tx = Transaction(
        business_id=business_id,
        type=tx_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category=category,
        description="test",
        occurred_at=occurred_at or datetime.now(timezone.utc),
    )
    db.add(tx)
    db.flush()
    return tx


# 1. Demande de conseil métier ------------------------------------------------


def test_voice_business_advice_returns_grounded_overview(client, voice, db_session, auth_context):
    _settings, use, _ = voice
    _seed_transaction(db_session, auth_context["business_id"], amount=12000)
    db_session.commit()

    use(["Conseille-moi pour améliorer mon commerce"])
    response = post_turn(client, key="voice-advice-0001")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Ventes" in body["reply"]
    assert _reply_matches_messages(body)
    # Un conseil ne crée aucune opération.
    assert db_session.query(Transaction).count() == 1


# 2. Analyse des ventes -------------------------------------------------------


def test_voice_sales_analysis_reports_backend_figures(client, voice, db_session, auth_context):
    _settings, use, _ = voice
    _seed_transaction(db_session, auth_context["business_id"], amount=7000)
    db_session.commit()

    use(["Combien ai-je vendu cette semaine ?"])
    response = post_turn(client, key="voice-sales-0001")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Ventes enregistrées" in body["reply"]
    assert "7 000 FCFA" in body["reply"]
    assert _reply_matches_messages(body)


# 3. Analyse des dépenses -----------------------------------------------------


def test_voice_expenses_analysis_reports_backend_figures(client, voice, db_session, auth_context):
    _settings, use, _ = voice
    _seed_transaction(
        db_session,
        auth_context["business_id"],
        tx_type=TransactionType.EXPENSE,
        amount=4500,
        category="transport",
    )
    db_session.commit()

    use(["Combien ai-je dépensé cette semaine ?"])
    response = post_turn(client, key="voice-expenses-0001")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Sorties professionnelles enregistrées" in body["reply"]
    assert "4 500 FCFA" in body["reply"]
    assert _reply_matches_messages(body)


# 4. Comparaison entre deux périodes -----------------------------------------


def test_voice_period_comparison_uses_previous_week(client, voice, db_session, auth_context):
    _settings, use, _ = voice
    now = datetime.now(timezone.utc)
    _seed_transaction(
        db_session, auth_context["business_id"], amount=10000, occurred_at=now
    )
    _seed_transaction(
        db_session,
        auth_context["business_id"],
        amount=5000,
        occurred_at=now - timedelta(days=7),
    )
    db_session.commit()

    use(["Mes ventes ont-elles augmenté cette semaine ?"])
    response = post_turn(client, key="voice-compare-0001")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Évolution des ventes" in body["reply"]
    assert "contre" in body["reply"]
    assert _reply_matches_messages(body)


# 5. Relance « Et hier ? » ----------------------------------------------------


def test_voice_followup_yesterday_keeps_the_previous_metric(client, voice, db_session, auth_context):
    _settings, use, _ = voice
    now = datetime.now(timezone.utc)
    _seed_transaction(
        db_session, auth_context["business_id"], amount=7000, occurred_at=now - timedelta(days=1)
    )
    _seed_transaction(db_session, auth_context["business_id"], amount=3000, occurred_at=now)
    db_session.commit()

    use(["Combien ai-je vendu cette semaine ?", "Et hier ?"])
    first = post_turn(client, key="voice-hier-0001")
    second = post_turn(client, key="voice-hier-0002")
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["conversation_id"] == first.json()["conversation_id"]
    assert "7 000 FCFA" in body["reply"]
    assert "hier" in body["reply"].lower()
    assert _reply_matches_messages(body)


# 6. Relance « Et mes dépenses ? » -------------------------------------------


def test_voice_followup_expenses_switches_metric(client, voice, db_session, auth_context):
    _settings, use, _ = voice
    now = datetime.now(timezone.utc)
    _seed_transaction(db_session, auth_context["business_id"], amount=9000, occurred_at=now)
    _seed_transaction(
        db_session,
        auth_context["business_id"],
        tx_type=TransactionType.EXPENSE,
        amount=2500,
        occurred_at=now,
        category="transport",
    )
    db_session.commit()

    use(["Combien ai-je vendu cette semaine ?", "Et mes dépenses ?"])
    first = post_turn(client, key="voice-dep-0001")
    second = post_turn(client, key="voice-dep-0002")
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["conversation_id"] == first.json()["conversation_id"]
    assert "Sorties professionnelles enregistrées" in body["reply"]
    assert "2 500 FCFA" in body["reply"]
    assert _reply_matches_messages(body)


# 7. Question ambiguë ---------------------------------------------------------


def test_voice_ambiguous_question_asks_for_precision(client, voice, db_session):
    _settings, use, _ = voice
    use(["Combien j'ai fait ?"])
    response = post_turn(client, key="voice-ambiguous-0001")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["reply"]
    assert body["requires_confirmation"] is False
    # Aucune opération financière n'est créée sur une question floue.
    assert db_session.query(Transaction).count() == 0
    assert _reply_matches_messages(body)


# 8. Isolation entre deux commerces ------------------------------------------


def test_voice_answers_are_isolated_between_businesses(raw_client, voice, db_session):
    _settings, use, _ = voice
    owner_a = register_user(raw_client, email="iso.a@example.com", business_name="Boutique A")
    owner_b = register_user(raw_client, email="iso.b@example.com", business_name="Boutique B")
    now = datetime.now(timezone.utc)
    _seed_transaction(db_session, owner_a["business_id"], amount=1000, occurred_at=now)
    _seed_transaction(db_session, owner_b["business_id"], amount=999999, occurred_at=now)
    db_session.commit()

    use(["Combien ai-je vendu cette semaine ?"])
    response = post_turn(
        raw_client, key="voice-iso-0001", headers=owner_a["headers"]
    )
    assert response.status_code == 200, response.text
    reply = response.json()["reply"]
    assert "1 000 FCFA" in reply
    assert "999 999" not in reply


# 9. Absence de données -------------------------------------------------------


def test_voice_absence_of_data_reports_zero_without_inventing(client, voice, db_session):
    _settings, use, _ = voice
    use(["Combien ai-je vendu cette semaine ?"])
    response = post_turn(client, key="voice-empty-0001")
    assert response.status_code == 200, response.text
    reply = response.json()["reply"]
    assert "0 FCFA" in reply
    assert _reply_matches_messages(response.json())


# 10. Panne du service d'intelligence ----------------------------------------


def test_voice_intelligence_failure_falls_back_to_factual_answer(
    client, voice, db_session, auth_context, monkeypatch
):
    _settings, use, _ = voice
    _seed_transaction(db_session, auth_context["business_id"], amount=6000)
    db_session.commit()

    def _boom(*args, **kwargs):
        raise RuntimeError("service d'intelligence indisponible")

    monkeypatch.setattr(message_processor, "answer_business_intelligence", _boom)

    use(["Combien ai-je vendu cette semaine ?"])
    response = post_turn(client, key="voice-advisor-down-0001")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Ventes enregistrées" in body["reply"]
    assert "6 000 FCFA" in body["reply"]
    assert _reply_matches_messages(body)


# 11. Confirmation puis annulation d'une opération financière ----------------


def test_voice_confirmation_and_cancellation_write_exactly_once(client, voice, db_session):
    _settings, use, _ = voice

    # Dépense guidée : « J'ai payé le transport » demande le montant.
    use(["J'ai payé le transport", "cinq mille cash"])
    clarification = post_turn(client, key="voice-cancel-preview-0")
    assert clarification.status_code == 200, clarification.text
    assert clarification.json()["requires_clarification"] is True
    preview = post_turn(client, key="voice-cancel-preview-1")
    assert preview.status_code == 200, preview.text
    assert preview.json()["requires_confirmation"] is True
    assert db_session.query(Transaction).count() == 0

    use(["annuler"])
    cancelled = post_turn(client, key="voice-cancel-no-1")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["requires_confirmation"] is False
    assert db_session.query(Transaction).count() == 0
    pending = db_session.query(PendingConfirmation).one()
    assert pending.status == PendingConfirmationStatus.CANCELLED

    use(["J'ai payé le transport", "cinq mille cash"])
    post_turn(client, key="voice-cancel-preview-2")
    preview2 = post_turn(client, key="voice-cancel-preview-3")
    assert preview2.status_code == 200, preview2.text
    assert preview2.json()["requires_confirmation"] is True

    use(["oui"])
    confirmed = post_turn(client, key="voice-cancel-yes-1")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["requires_confirmation"] is False
    expenses = (
        db_session.query(Transaction)
        .filter_by(type=TransactionType.EXPENSE)
        .all()
    )
    assert len(expenses) == 1
    assert expenses[0].amount == 5000


# 12. Étanchéité entre canaux -------------------------------------------------


def test_voice_cannot_confirm_a_whatsapp_pending_confirmation(client, voice, db_session, auth_context):
    _settings, use, _ = voice
    business_id = auth_context["business_id"]

    whatsapp = Conversation(
        business_id=business_id,
        channel="whatsapp",
        channel_user_id="+22890000000",
        state=ConversationState.AWAITING_TRANSACTION_CONFIRMATION,
    )
    db_session.add(whatsapp)
    db_session.flush()
    payload = PendingConfirmationPayload(
        source_message_id=None,
        source_text="J'ai vendu 5 000 FCFA de riz, payée en espèces.",
        operations=[
            TransactionOperationDraft(
                operation_index=1,
                transaction_type=TransactionType.CASH_SALE,
                amount=5000,
                currency="XOF",
                category="Vente",
                payment_method=PaymentMethod.CASH,
                description="Vente de riz",
                occurred_at=datetime.now(timezone.utc),
            )
        ],
    )
    pending = create_pending_confirmation(
        db_session,
        business_id=business_id,
        conversation_id=whatsapp.id,
        payload=payload,
    )
    db_session.commit()
    whatsapp_pending_id = pending.id

    use(["oui"])
    response = post_turn(client, key="voice-cross-channel-0001")
    assert response.status_code == 200, response.text

    db_session.expire_all()
    whatsapp_pending = db_session.get(PendingConfirmation, whatsapp_pending_id)
    assert whatsapp_pending.status == PendingConfirmationStatus.PENDING
    assert db_session.query(Transaction).count() == 0
    # La confirmation WhatsApp n'est pas exposée dans le tour vocal.
    assert response.json()["pending_confirmation_id"] is None
