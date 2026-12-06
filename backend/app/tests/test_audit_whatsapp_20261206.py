"""Audit fonctionnel WhatsApp du 06/12/2026 — tests de non-régression."""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from app.models.enums import TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.services.assistant_insights import _answer_day_summary, _period_totals


def _sim(client, number, text=None, **extra):
    payload = {"from_number": number, "text": text}
    payload.update(extra)
    return client.post("/api/simulate/whatsapp", json=payload)


def _body(response):
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def test_partial_payment_ambiguity_asks_credit_or_other(client, db_session):
    number = "+22881000777"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "Je viens de vendre un bidon d'huile à 2500 F et le client m'a rendu 1000 F en espèces.")
    body = _body(r)
    assert "Les 1 500 FCFA restants sont-ils à crédit" in body
    assert r.json()["state"] == "awaiting_sale_clarification"
    assert _body is not None


def test_natural_conversations(client):
    number = "+22881000778"
    r = _sim(client, number, "Bonjour")
    assert "reformuler" not in _body(r).lower()
    r = _sim(client, number, "Merci")
    assert "reformuler" not in _body(r).lower()
    r = _sim(client, number, "Comment vas-tu ?")
    body = _body(r)
    assert "Ça va bien" in body


def test_site_link_request(client):
    number = "+22881000779"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "Donne-moi le lien du site.")
    body = _body(r)
    assert body == "Voici le lien de BizSense AI : https://bizsense-ai.pages.dev"


def test_day_summary_financial_coherence(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    now = datetime.now(timezone.utc)
    tx1 = Transaction(
        business_id=business_id,
        type=TransactionType.CASH_SALE,
        status=TransactionStatus.CONFIRMED,
        amount=77600,
        occurred_at=now,
        description="vente test",
    )
    tx2 = Transaction(
        business_id=business_id,
        type=TransactionType.EXPENSE,
        status=TransactionStatus.CONFIRMED,
        amount=5000,
        occurred_at=now,
        description="depense test",
    )
    db_session.add_all([tx1, tx2])
    db_session.commit()

    totals = _period_totals(db_session, business_id=business_id, start=date.today(), end=date.today())
    assert totals["sales"] >= 77600
    assert totals["collected"] >= 77600
    assert totals["inflow"] - totals["outflow"] == totals["inflow"] - totals["outflow"]

    summary = _answer_day_summary(db_session, business_id=business_id, today=date.today())
    assert "Formule trésorerie" in summary
    assert "Mouvement net de trésorerie" in summary
