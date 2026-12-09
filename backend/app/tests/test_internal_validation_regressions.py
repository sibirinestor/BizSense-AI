"""Validation interne pré-pilote — anomalies reproduites, données synthétiques."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.services.transaction_extraction import DeterministicTransactionExtractor

TZ = ZoneInfo("Africa/Lome")
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=TZ)


def _extract(text: str):
    return DeterministicTransactionExtractor(default_timezone="Africa/Lome").extract(text, now=NOW)


def test_client_me_doit_encore_does_not_invent_customer_name():
    result = _extract("Le client me doit encore 10 mille.")

    assert result.needs_clarification is True
    if result.operations:
        assert result.operations[0].amount == 10000
        assert result.operations[0].customer_name in (None, "")
    question = (result.clarification_question or "") + " ".join(
        op.clarification_question or "" for op in result.operations
    )
    assert "client" in question.lower()
    assert "encore" not in (result.operations[0].customer_name or "" if result.operations else "")


def test_achete_marchandises_a_credit_is_ambiguous_credit_direction():
    result = _extract("J'ai acheté des marchandises à crédit pour 10 000.")

    assert result.operations == []
    assert result.needs_clarification is True
    question = (result.clarification_question or "").lower()
    assert "crédit" in question or "credit" in question
    assert "fournisseur" in question
    assert "client" in question
    # Rien n'est transformé en vente client ni en achat déjà payé.
    assert not result.success


def test_achete_marchandises_a_credit_with_customer_payment_cannot_silently_be_cash_sale():
    result = _extract("J'ai acheté des marchandises à crédit pour 10 000 cash.")

    # Même avec un moyen de paiement accidentellement présent, la direction du
    # crédit reste ambiguë. Pas de CREDIT_SALE ni STOCK_PURCHASE silencieuse.
    assert result.operations == []
    assert result.needs_clarification is True


def test_partial_payment_on_les_X_keeps_total_paid_and_due(client, db_session, auth_context):
    number = "+22879999101"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})
    response = client.post(
        "/api/simulate/whatsapp",
        json={
            "from_number": number,
            "text": "J'ai vendu 1 sac de riz à 25 000. On m'a donné 15 000 sur les 25 000.",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    if "en cash ou en mobile money" in body or "cash ou en mobile money" in body:
        followup = client.post(
            "/api/simulate/whatsapp", json={"from_number": number, "text": "cash"}
        )
        assert followup.status_code == 200, followup.text
        body = followup.json()["outbound_messages"][0]["body_text"]
    if "client" in body.lower() and ("reste" in body.lower() or "restants" in body.lower()):
        followup = client.post(
            "/api/simulate/whatsapp", json={"from_number": number, "text": "client Koffi"}
        )
        assert followup.status_code == 200, followup.text
        body = followup.json()["outbound_messages"][0]["body_text"]
    assert "25 000" in body
    assert "15 000" in body
    assert "10 000" in body
    assert "Reste à payer" in body or "Reste à recouvrer" in body
    assert body.count("25 000") >= 1


def test_conversation_cancel_supports_owner_contribution_already_cancellable_by_backend(
    client, db_session, auth_context
):
    from datetime import timedelta, timezone
    from sqlalchemy import select

    from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
    from app.models.finance import Transaction
    from app.models.merchant import FinancialAccount

    business_id = auth_context["business_id"]
    account = FinancialAccount(
        business_id=business_id,
        name="Caisse test",
        account_type="cash",
        currency="XOF",
        opening_balance=0,
        current_balance=5000,
    )
    db_session.add(account)
    db_session.flush()
    tx = Transaction(
        business_id=business_id,
        account_id=account.id,
        type=TransactionType.OWNER_CONTRIBUTION,
        status=TransactionStatus.CONFIRMED,
        amount=5000,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category="apport",
        occurred_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    db_session.add(tx)
    db_session.commit()

    number = "+22879999102"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})
    client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "Annuler la dernière opération"},
    )
    response = client.post(
        "/api/simulate/whatsapp", json={"from_number": number, "text": "1"}
    )
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"].lower()
    assert "annul" in body
    reversal = db_session.execute(
        select(Transaction).where(Transaction.reversal_of_id == tx.id)
    ).scalar_one_or_none()
    assert reversal is not None
    assert reversal.amount == 5000
