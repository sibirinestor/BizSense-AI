"""Confirmation et annulation d'un aperçu de vente (sale_preview) depuis l'interface.

Ces tests vérifient que la route de décision réutilise exclusivement le
service métier ``sale_conversation_service`` (aucune règle financière dupliquée),
l'isolation entre commerces, l'idempotence et l'absence d'écriture en cas de
refus ou d'annulation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.models.conversation import Conversation
from app.models.enums import (
    ConversationState,
    PendingConfirmationStatus,
)
from app.models.finance import PendingConfirmation, Transaction
from app.models.sales import Sale
from app.schemas.sale_extraction import SaleDraftLine, SaleDraftPayload
from app.services.conversation_service import get_or_create_voice_conversation
from app.services.sale_conversation_service import (
    create_sale_pending_confirmation,
)
from app.tests.conftest import register_user

COOKIE_MODE = {"X-BizSense-Session-Mode": "cookie"}


def _sale_pending(db, *, business_id, user_id, lines, **kw):
    conversation = get_or_create_voice_conversation(
        db, business_id=business_id, user_id=user_id
    )
    payload = SaleDraftPayload(
        source_text="vente test",
        sale_date=datetime.now(timezone.utc),
        lines=lines,
        amount_paid=kw.get("amount_paid", 0),
        paid_in_full=kw.get("paid_in_full", False),
        payment_method=kw.get("payment_method"),
    )
    pending = create_sale_pending_confirmation(
        db, business_id=business_id, conversation_id=conversation.id, payload=payload
    )
    pending.expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=kw.get("expires_in_minutes", 30)
    )
    db.commit()
    return pending


def _product_id(client, name="Riz", sale_price=18000, unit="sac", headers=None):
    kwargs = {"headers": headers} if headers else {}
    r = client.post(
        "/api/products",
        json={"name": name, "unit": unit, "sale_price": sale_price},
        **kwargs,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _line(description="Riz", quantity="2", unit="sac", unit_price=18000, product_id=None):
    return SaleDraftLine(
        description=description,
        product_id=product_id,
        quantity=Decimal(quantity) if quantity is not None else None,
        unit=unit,
        unit_price=unit_price,
        price_source="merchant",
    )


def test_sale_confirm_creates_sale_once(client, auth_context, db_session):
    pid = _product_id(client, name="Riz", sale_price=18000, unit="sac")
    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        lines=[_line(product_id=pid)],
        amount_paid=36000,
        paid_in_full=True,
        payment_method="cash",
    )

    response = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["kind"] == "sale_preview"
    assert body["status"] == "confirmed"
    assert body["sale_id"] is not None
    assert body["conversation_state"] == "idle"
    assert body["transactions"] == []
    assert "Vente enregistrée" in body["message"]

    db_session.expire_all()
    assert db_session.query(Sale).count() == 1
    sale = db_session.query(Sale).one()
    assert sale.total_amount == 36000
    assert sale.amount_paid == 36000
    conversation = db_session.get(Conversation, pending.conversation_id)
    assert conversation.state is ConversationState.IDLE

    # Second confirm : idempotent, aucune vente supplémentaire.
    again = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert again.status_code == 200
    assert again.json()["ok"] is True
    assert "déjà" in again.json()["message"].lower()
    db_session.expire_all()
    assert db_session.query(Sale).count() == 1


def test_sale_cancel_creates_nothing(client, auth_context, db_session):
    pid = _product_id(client, name="Riz", sale_price=18000, unit="sac")
    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        lines=[_line(product_id=pid)],
        amount_paid=36000,
        paid_in_full=True,
        payment_method="cash",
    )

    response = client.post(f"/api/pending-confirmations/{pending.id}/cancel")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["kind"] == "sale_preview"
    assert body["status"] == "cancelled"
    assert body["sale_id"] is None

    db_session.expire_all()
    assert db_session.query(Sale).count() == 0
    assert db_session.query(Transaction).count() == 0
    assert db_session.get(PendingConfirmation, pending.id).status is (
        PendingConfirmationStatus.CANCELLED
    )

    # Confirmer après annulation ne réactive rien.
    after = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert after.status_code == 200
    assert after.json()["ok"] is False
    db_session.expire_all()
    assert db_session.query(Sale).count() == 0


def test_sale_multi_product(client, auth_context, db_session):
    pid_riz = _product_id(client, name="Riz", sale_price=18000, unit="sac")
    pid_huile = _product_id(client, name="Huile", sale_price=4000, unit="bidon")
    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        lines=[
            _line("Riz", "2", "sac", 18000, product_id=pid_riz),
            _line("Huile", "1", "bidon", 4000, product_id=pid_huile),
        ],
        amount_paid=40000,
        paid_in_full=True,
        payment_method="cash",
    )

    response = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    db_session.expire_all()
    sale = db_session.query(Sale).one()
    assert sale.total_amount == 2 * 18000 + 4000
    assert len(sale.lines) == 2


def test_sale_unknown_product_confirms_as_free_line(client, auth_context, db_session):
    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        lines=[_line("riz inconnu", "2", "sac", 18000)],
        amount_paid=36000,
        paid_in_full=True,
        payment_method="cash",
    )

    response = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True

    db_session.expire_all()
    sale = db_session.query(Sale).one()
    assert sale.total_amount == 36000
    assert len(sale.lines) == 1
    assert sale.lines[0].product_id is None
    assert sale.lines[0].description == "riz inconnu"
    assert db_session.get(PendingConfirmation, pending.id).status is (
        PendingConfirmationStatus.CONFIRMED
    )


def test_sale_expired_is_refused(client, auth_context, db_session):
    pid = _product_id(client, name="Riz", sale_price=18000, unit="sac")
    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        lines=[_line(product_id=pid)],
        amount_paid=36000,
        paid_in_full=True,
        payment_method="cash",
        expires_in_minutes=-5,
    )

    response = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert response.status_code == 200
    assert response.json()["ok"] is False
    db_session.expire_all()
    assert db_session.get(PendingConfirmation, pending.id).status is (
        PendingConfirmationStatus.EXPIRED
    )
    assert db_session.query(Sale).count() == 0


def test_sale_another_merchant_cannot_decide(raw_client, auth_context, db_session):
    pid = _product_id(raw_client, name="Riz", sale_price=18000, unit="sac", headers=auth_context["headers"])
    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        lines=[_line(product_id=pid)],
        amount_paid=36000,
        paid_in_full=True,
        payment_method="cash",
    )
    other = register_user(raw_client, email="intruder.sale@example.com")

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
    assert db_session.query(Sale).count() == 0


def test_sale_unknown_preview_returns_404(client):
    response = client.post("/api/pending-confirmations/inconnu/confirm")
    assert response.status_code == 404


def test_sale_decisions_require_csrf(raw_client, db_session):
    account = register_user(raw_client, email="cookie.sale@example.com")
    pid = _product_id(raw_client, name="Riz", sale_price=18000, unit="sac", headers=account["headers"])
    pending = _sale_pending(
        db_session,
        business_id=account["business_id"],
        user_id=account["user"]["id"],
        lines=[_line(product_id=pid)],
        amount_paid=36000,
        paid_in_full=True,
        payment_method="cash",
    )
    raw_client.cookies.clear()
    login = raw_client.post(
        "/api/auth/login",
        json={"email": "cookie.sale@example.com", "password": "Password123!"},
        headers=COOKIE_MODE,
    )
    assert login.status_code == 200, login.text

    denied = raw_client.post(
        f"/api/pending-confirmations/{pending.id}/confirm", headers=COOKIE_MODE
    )
    assert denied.status_code == 403
    db_session.expire_all()
    assert db_session.query(Sale).count() == 0

    csrf = raw_client.cookies.get("bizsense_csrf")
    allowed = raw_client.post(
        f"/api/pending-confirmations/{pending.id}/confirm",
        headers={**COOKIE_MODE, "X-CSRF-Token": csrf},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["ok"] is True
    db_session.expire_all()
    assert db_session.query(Sale).count() == 1


def test_sale_clarification_keeps_pending(client, auth_context, db_session):
    # A line whose product exists but quantity is missing → clarification question.
    pid = _product_id(client, name="Riz", sale_price=18000, unit="sac")
    pending = _sale_pending(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
        lines=[SaleDraftLine(description="Riz", product_id=pid, quantity=None, unit="sac", unit_price=18000, price_source="merchant")],
        amount_paid=0,
        paid_in_full=False,
        payment_method=None,
    )

    response = client.post(f"/api/pending-confirmations/{pending.id}/confirm")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is False
    assert body["conversation_state"] == "awaiting_sale_clarification"

    db_session.expire_all()
    assert db_session.query(Sale).count() == 0
    assert db_session.get(PendingConfirmation, pending.id).status is (
        PendingConfirmationStatus.PENDING
    )
    assert "Quelle quantité" in body["message"]
