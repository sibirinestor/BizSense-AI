from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.api.deps import get_transcription_provider
from app.main import app
from app.models.accounting import DailyAccountClose
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount
from app.services.financial_analysis_provider import FinancialAnalysisResult
from app.services.transaction_extraction import DeterministicTransactionExtractor
from app.transcription.simulated import SimulatedTranscriptionProvider


def _sim(client, number: str, text: str | None, **extra):
    payload = {"from_number": number, "text": text, **extra}
    return client.post("/api/simulate/whatsapp", json=payload)


def _seed_close(db, business_id: str, *, close_date: date | None = None):
    close_date = close_date or datetime.now(ZoneInfo("Africa/Lome")).date()
    now = datetime.now(timezone.utc)
    account = FinancialAccount(
        business_id=business_id,
        name="Caisse cash",
        account_type="cash",
        currency="XOF",
        opening_balance=5000,
        current_balance=7000,
        created_at=now - timedelta(days=30),
        updated_at=now,
    )
    db.add(account)
    db.flush()
    db.add(
        Transaction(
            business_id=business_id,
            account_id=account.id,
            type=TransactionType.CASH_SALE,
            status=TransactionStatus.CONFIRMED,
            amount=2000,
            currency="XOF",
            payment_method=PaymentMethod.CASH,
            category="vente",
            description="vente test",
            occurred_at=datetime.combine(close_date, time(9, 0), tzinfo=timezone.utc),
        )
    )
    close = DailyAccountClose(
        business_id=business_id,
        account_id=account.id,
        close_date=close_date,
        theoretical_balance=7000,
        declared_balance=6500,
        difference=-500,
        currency="XOF",
        status="closed",
        idempotency_key=f"mvp-close-{uuid4().hex}",
        closed_at=now,
    )
    db.add(close)
    db.commit()
    return close


class FakeAnalysisProvider:
    name = "fake"

    def __init__(self):
        self.calls = 0

    async def analyze(self, snapshot):
        self.calls += 1
        return FinancialAnalysisResult(
            provider="fake",
            model="fake-model",
            payload={
                "summary": "Les mouvements de la période sont cohérents avec la clôture.",
                "facts": [
                    {
                        "statement": "Solde théorique calculé par le backend.",
                        "reference": "close.theoretical_balance",
                        "amount": snapshot.references["close.theoretical_balance"],
                    }
                ],
                "hypotheses": [
                    {
                        "statement": "Une dépense a peut-être été oubliée.",
                        "reason": "L'écart est négatif.",
                        "confidence": "low",
                    }
                ],
                "missing_data": [],
                "recommendations": [
                    {"action": "Vérifier les dépenses de la journée.", "priority": "medium"}
                ],
                "confidence": {"level": "medium", "score": 70, "reasons": ["test"]},
            },
        )


def test_explicit_date_is_not_replaced_by_today():
    tz = ZoneInfo("Africa/Lome")
    now = datetime(2026, 11, 24, 10, 0, tzinfo=tz)
    target = date(2026, 11, 20)
    result = DeterministicTransactionExtractor("Africa/Lome").extract(
        "J'ai vendu 5 000 cash le 20 novembre", now=now
    )
    assert result.success is True
    assert result.operations[0].occurred_at.date() == target


def test_bare_amount_never_becomes_an_expense(client):
    number = "+22874000001"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "5 000 cash")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"].lower()
    assert "type d'opération" in body or "type d’opération" in body
    assert client.get("/api/transactions").json() == []
    assert client.get("/api/pending-confirmations?status=pending").json() == []


def test_balance_declaration_is_never_recorded_as_expense(client):
    number = "+22874000002"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "Mon solde cash est 50 000")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"].lower()
    assert "déclaration de solde" in body
    assert "dépense" in body
    assert client.get("/api/transactions").json() == []
    assert client.get("/api/pending-confirmations?status=pending").json() == []


def test_sale_phrase_with_en_caisse_is_not_a_balance_declaration(client):
    number = "+22874000008"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "J'ai vendu 4 000 en caisse")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"].lower()
    assert "confirmer" in body
    assert response.json()["state"] == "awaiting_transaction_confirmation"


def test_imperative_weekly_summary_is_answered(client, db_session, auth_context):
    _seed_close(db_session, auth_context["business_id"])
    number = "+22874000009"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "Fais-moi le bilan de la semaine.")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "Ta semaine du" in body


def test_ambiguous_multiple_amounts_require_reformulation(client):
    number = "+22874000003"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "J'ai vendu 5 000 et 3 000 cash")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"].lower()
    assert "ambigu" in body or "reformule" in body
    assert client.get("/api/transactions").json() == []
    assert client.get("/api/pending-confirmations?status=pending").json() == []


def test_first_message_operation_is_processed_and_visible_in_dashboard(client):
    number = "+22874000004"
    response = _sim(client, number, "J'ai vendu 12 500 cash")
    assert response.status_code == 200
    replies = [m["body_text"] for m in response.json()["outbound_messages"]]
    assert len(replies) == 2
    assert "Bienvenue" in replies[0]
    assert "confirmer" in replies[1].lower()
    assert response.json()["state"] == "awaiting_transaction_confirmation"

    confirmation = _sim(client, number, "1")
    assert confirmation.status_code == 200
    transactions = client.get("/api/transactions").json()
    assert len(transactions) == 1
    assert transactions[0]["type"] == "cash_sale"
    assert transactions[0]["amount"] == 12500

    accounts = client.get("/api/financial-accounts").json()
    cash = next(item for item in accounts if item["account_type"] == "cash")
    assert cash["theoretical_balance"] == 12500

    summary = client.get("/api/reports/weekly-summary")
    assert summary.status_code == 200
    assert summary.json()["activity"]["sales_total"] >= 12500
    assert summary.json()["accounts"][0]["theoretical_balance"] == 12500


def test_first_message_audio_is_transcribed_and_not_written_before_confirmation(client):
    app.dependency_overrides[get_transcription_provider] = lambda: SimulatedTranscriptionProvider(
        text="J'ai vendu 7 000 cash"
    )
    try:
        number = "+22874000005"
        response = _sim(
            client,
            number,
            None,
            message_type="audio",
            media_id="mvp-audio-1",
            media_mime_type="audio/ogg",
        )
        assert response.status_code == 200, response.text
        replies = [m["body_text"] for m in response.json()["outbound_messages"]]
        assert len(replies) == 2
        assert "Bienvenue" in replies[0]
        assert "confirmer" in replies[1].lower()
        assert client.get("/api/transactions").json() == []
        assert len(client.get("/api/pending-confirmations?status=pending").json()) == 1
    finally:
        app.dependency_overrides.pop(get_transcription_provider, None)


def test_ai_intent_is_explicit_when_provider_is_disabled(client, db_session, auth_context):
    _seed_close(db_session, auth_context["business_id"])
    number = "+22874000006"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "Analyse ma dernière clôture")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"].lower()
    assert "je ne peux pas faire cette analyse" in body
    assert "pas configurée" not in body
    assert len(client.get("/api/transactions").json()) == 1


def test_ai_intent_uses_validated_snapshot_with_injected_provider(
    client, db_session, auth_context, monkeypatch
):
    _seed_close(db_session, auth_context["business_id"])
    provider = FakeAnalysisProvider()
    from app.services import assistant_insights

    monkeypatch.setattr(
        assistant_insights,
        "get_settings",
        lambda: SimpleNamespace(financial_analysis_provider="rodium"),
    )
    monkeypatch.setattr(
        "app.services.financial_analysis_service.build_financial_analysis_provider",
        lambda: provider,
    )

    number = "+22874000007"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "Analyse ma dernière clôture")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    # Réaction courte et déterministe : aucun pavé IA, aucune clé technique.
    assert "Dernière clôture" in body
    assert "Hypothèses" not in body
    assert "Faits vérifiés" not in body
    assert "close.difference" not in body
    assert "Confiance" not in body
    assert provider.calls == 1
    assert len(client.get("/api/transactions").json()) == 1


def test_same_wa_id_on_two_phone_number_ids_does_not_raise(db_session, auth_context):
    from app.services.conversation_service import get_or_create_merchant

    first = get_or_create_merchant(
        db_session,
        wa_id="+22899990000",
        phone_number_id="phone-a",
        sender_name="Awa",
    )
    second = get_or_create_merchant(
        db_session,
        wa_id="+22899990000",
        phone_number_id="phone-b",
        sender_name="Awa",
    )
    db_session.commit()
    assert first[0].id == second[0].id
    assert first[2].id != second[2].id
    assert first[1].id == second[1].id


def test_ai_analysis_flags_residual_and_receivables_not_cash():
    from app.schemas.financial_analysis import FinancialAnalysisResultPayload
    from app.services.assistant_insights import _format_ai_analysis

    payload = FinancialAnalysisResultPayload(
        summary="Un excédent reste à expliquer.",
        facts=[
            {
                "statement": "Écart de clôture.",
                "reference": "close.difference",
                "amount": 15000,
            },
            {
                "statement": "Ventes mobile money de la période.",
                "reference": "period.mobile_money_sales_total",
                "amount": 10000,
            },
            {
                "statement": "Créances ouvertes.",
                "reference": "receivables.total_outstanding",
                "amount": 35000,
            },
        ],
        hypotheses=[],
        missing_data=[],
        recommendations=[],
        confidence={"level": "medium", "score": 58, "reasons": ["test"]},
    )
    text = _format_ai_analysis(
        payload, SimpleNamespace(close_date=date(2026, 12, 1))
    )
    assert "il resterait 5 000 FCFA" in text
    assert "Créances ouvertes" in text
    assert "pas encore reçu" in text
    assert "close.difference" not in text


def test_merchant_language_point_and_balance_requests(client, db_session, auth_context):
    """Formulations orales : « fais le point » et « balance moi le business »
    doivent donner le bilan du jour, pas une demande de précision."""
    number = "+22874000008"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "fais le point stp")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "Bilan du jour" in body

    response = _sim(client, number, "balance moi le business")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "Bilan du jour" in body


def test_sale_extraction_prompt_covers_merchant_shorthand():
    from app.ai.sale_extraction import _SYSTEM_PROMPT

    assert "vdu" in _SYSTEM_PROMPT
    assert "5k" in _SYSTEM_PROMPT


def test_merchant_shorthand_sale_phrase_parsed():
    """« vdu 3 sacs de riz 1500 cash » : quantité + prix unitaire ambigu."""
    from app.ai.sale_extraction import parse_product_phrase

    line = parse_product_phrase("vdu 3 sacs de riz 1500 cash")
    assert line is not None
    assert float(line.quantity) == 3
    assert line.unit_price == 1500
    assert "riz" in line.product_text.lower()


def test_attached_quantity_and_unit_price_phrase_parsed():
    """« 4sacs de riz l'unité est à 4000 » : quantité accolée + prix unitaire."""
    from app.ai.sale_extraction import parse_product_phrase

    line = parse_product_phrase("J'ai vendu 4sacs de riz l'unité est à 4000F en espèces")
    assert line is not None
    assert float(line.quantity) == 4
    assert line.unit_price == 4000
    assert line.line_total is None
    assert line.price_ambiguous is False
    assert "riz" in line.product_text.lower()


def test_create_product_with_initial_stock_and_patch_quantity(client, db_session):
    """Stock initial tracé à la création ; PATCH quantité nu refusé (RC1).

    Changement justifié : l'ancien PATCH ``quantity`` écrivait le stock
    sans mouvement ni audit. Il est désormais refusé en 422 avec un
    message guidé vers le mouvement tracé, et la quantité initiale de
    création laisse un mouvement IN « Stock initial ».
    """
    from sqlalchemy import select

    from app.models.stock import STOCK_MOVEMENT_IN, StockMovement

    response = client.post(
        "/api/products",
        json={
            "name": "Riz stock initial",
            "unit": "sac",
            "track_stock": True,
            "initial_quantity": 25,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["track_stock"] is True
    assert float(body["quantity"]) == 25

    db_session.expire_all()
    movements = db_session.execute(
        select(StockMovement).where(StockMovement.product_id == body["id"])
    ).scalars().all()
    assert len(movements) == 1
    assert movements[0].movement_type == STOCK_MOVEMENT_IN
    assert float(movements[0].quantity) == 25
    assert movements[0].reference_type == "initial"

    patched = client.patch(f"/api/products/{body['id']}", json={"quantity": 30})
    assert patched.status_code == 422, patched.text
    assert "mouvement tracé" in patched.text
    current = client.get(f"/api/products/{body['id']}")
    assert float(current.json()["quantity"]) == 25


def test_technical_failure_messages_are_plain_for_merchants():
    """Aucun message technique (provider, configuration serveur…) ne doit
    partir tel quel vers le commerçant."""
    from app.services.message_processor import SALE_AI_UNAVAILABLE_MESSAGE

    assert "service de compréhension" not in SALE_AI_UNAVAILABLE_MESSAGE
    assert "Réessaie dans un instant" in SALE_AI_UNAVAILABLE_MESSAGE
    assert "rien n'a été enregistré" in SALE_AI_UNAVAILABLE_MESSAGE


def test_multi_operation_message_previews_both_operations(client, db_session):
    """« vendu …, transport … » dans un seul message : l aperçu liste les deux
    opérations, et l annulation n écrit rien."""
    number = "+22874000021"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "j'ai vendu 2 sacs à 1500 chacun, transport 500 cash")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "3 000" in body
    assert "500" in body
    assert client.get("/api/transactions").json() == []

    _sim(client, number, "annuler")
    assert client.get("/api/transactions").json() == []


def test_repeat_last_operation_previews_duplicate(client, db_session):
    """« La même chose » après confirmation : nouvel aperçu identique, rien
    d'écrit tant que le nouvel aperçu n'est pas confirmé."""
    number = "+22874000031"
    _sim(client, number, "Bonjour")
    _sim(client, number, "j'ai vendu 2 sacs de riz à 1500 chacun cash")
    _sim(client, number, "1")
    assert len(client.get("/api/transactions").json()) == 1

    response = _sim(client, number, "la même chose")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "3 000" in body
    # Toujours un seul enregistrement tant que le nouvel aperçu n'est pas confirmé.
    assert len(client.get("/api/transactions").json()) == 1

    _sim(client, number, "annuler")
    assert len(client.get("/api/transactions").json()) == 1


def test_pronoun_customer_resolved_from_context(client, db_session):
    """« il a pris… à crédit » puis « lui » : le client se résout depuis le
    message précédent nommant Kossi, sans inventer."""
    number = "+22874000032"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Kossi est passé à la boutique")
    response = _sim(client, number, "il a pris un sac de riz à 5000 à crédit")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "À quel client" in body

    response = _sim(client, number, "lui")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "Kossi" in body
    _sim(client, number, "annuler")


def test_yesterday_sale_and_tomorrow_due_dates_are_stored(client, db_session):
    from datetime import timedelta

    from sqlalchemy import select

    from app.models.finance import CustomerReceivable
    from app.models.sales import Sale

    number = "+22874000033"
    _sim(client, number, "Bonjour")
    _sim(client, number, "hier j'ai vendu 2 sacs de riz à 1500 chacun cash")
    _sim(client, number, "1")
    sale = db_session.execute(select(Sale)).scalars().one()
    from zoneinfo import ZoneInfo

    yesterday = datetime.now(ZoneInfo("Africa/Lome")).date() - timedelta(days=1)
    assert sale.sale_date.date() == yesterday

    _sim(client, number, "j'ai vendu 1 sac de riz à 5000 à crédit pour Kossi, il paiera demain")
    _sim(client, number, "1")
    receivable = db_session.execute(select(CustomerReceivable)).scalars().one()
    tomorrow = datetime.now(ZoneInfo("Africa/Lome")).date() + timedelta(days=1)
    assert receivable.due_date is not None
    assert receivable.due_date.date() == tomorrow


def test_bank_account_question_never_invents_balance(client, db_session):
    number = "+22874000034"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "Combien ai-je sur mon compte bancaire ?")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "pas de compte bancaire" in body


def test_filter_period_buttons_answer_day_and_yesterday(client, db_session):
    """Identifiants des menus interactifs : période → bilan chiffré backend."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    number = "+22874000035"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "filter:period:today")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "Bilan du jour" in body

    yesterday = datetime.now(ZoneInfo("Africa/Lome")).date() - timedelta(days=1)
    response = _sim(client, number, "Quel était mon bilan hier ?")
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert yesterday.isoformat() in body
