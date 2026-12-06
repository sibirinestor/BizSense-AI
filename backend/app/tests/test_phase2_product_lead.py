from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select

from app.api.deps import _simulated_provider
from app.models.audit import AuditLog
from app.models.enums import MessageType, PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount, WhatsAppIdentity, WhatsAppLinkCode
from app.schemas.conversation import SimulatedInboundMessage
from app.services.conversation_service import get_or_create_merchant
from app.services.message_processor import process_inbound_message


def _account(db, business_id: str, *, opening: int, account_type: str = "cash") -> FinancialAccount:
    account = FinancialAccount(
        business_id=business_id,
        name="Caisse cash" if account_type == "cash" else "Mobile Money",
        account_type=account_type,
        currency="XOF",
        opening_balance=opening,
        current_balance=opening,
        created_at=datetime.now(timezone.utc) - timedelta(days=30),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(account)
    db.flush()
    return account


def _tx(
    db,
    business_id: str,
    account: FinancialAccount,
    *,
    tx_type: TransactionType,
    amount: int,
    category: str | None = "divers",
    occurred_at: datetime,
    method: PaymentMethod = PaymentMethod.CASH,
) -> Transaction:
    tx = Transaction(
        business_id=business_id,
        account_id=account.id,
        type=tx_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=method,
        category=category,
        description="test",
        occurred_at=occurred_at,
    )
    db.add(tx)
    db.flush()
    return tx


def _last_week_monday() -> date:
    today = datetime.now(timezone.utc).date()
    return today - timedelta(days=today.weekday() + 7)


def test_weekly_summary_uses_expected_formula_and_complete_status(
    client, auth_context, db_session
):
    cash = _account(db_session, auth_context["business_id"], opening=10000)
    mobile = _account(
        db_session, auth_context["business_id"], opening=5000, account_type="mobile_money"
    )
    start = _last_week_monday()
    for index in range(7):
        day = start + timedelta(days=index)
        occurred = datetime.combine(day, time(12), tzinfo=timezone.utc)
        _tx(
            db_session,
            auth_context["business_id"],
            cash,
            tx_type=TransactionType.CASH_SALE,
            amount=2000,
            occurred_at=occurred,
        )
        if index == 0:
            _tx(
                db_session,
                auth_context["business_id"],
                cash,
                tx_type=TransactionType.EXPENSE,
                amount=1000,
                category="transport",
                occurred_at=occurred,
            )
        if index == 1:
            _tx(
                db_session,
                auth_context["business_id"],
                mobile,
                tx_type=TransactionType.EXPENSE,
                amount=200,
                category="frais mobile money",
                method=PaymentMethod.MOBILE_MONEY,
                occurred_at=occurred,
            )
    db_session.commit()

    week_end = start + timedelta(days=6)
    for account, declared in ((cash, 23000), (mobile, 4800)):
        response = client.post(
            "/api/reconciliations",
            json={
                "account_id": account.id,
                "close_date": week_end.isoformat(),
                "declared_balance": declared,
            },
            headers={"Idempotency-Key": f"close-{account.id}"},
        )
        assert response.status_code == 201, response.text

    response = client.get(
        "/api/reports/weekly-summary", params={"week_start": start.isoformat()}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["opening_balance_total"] == 15000
    assert body["collected_sales_total"] == 14000
    assert body["activity"]["credit_sales_total"] == 0
    assert body["expenses_total"] == 1000
    assert body["mobile_money_fees_total"] == 200
    assert body["personal_withdrawals_total"] == 0
    assert body["expected_cash_total"] == 27800
    assert body["declared_cash_total"] == 27800
    assert body["gap_total"] == 0
    assert body["quality"]["status"] == "COMPLET"
    # La formule de la spec est vérifiée explicitement.
    expected = (
        body["opening_balance_total"]
        + body["collected_sales_total"]
        + body["repayments_received_total"]
        - body["expenses_total"]
        - body["mobile_money_fees_total"]
        - body["personal_withdrawals_total"]
    )
    assert expected == body["expected_cash_total"]


def test_weekly_summary_is_insufficient_without_declared_balances(
    client, auth_context, db_session
):
    account = _account(db_session, auth_context["business_id"], opening=10000)
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.CASH_SALE,
        amount=2000,
        occurred_at=datetime.now(timezone.utc),
    )
    db_session.commit()

    response = client.get("/api/reports/weekly-summary")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["quality"]["status"] == "INSUFFISANT"
    assert body["quality"]["reasons"]


def test_confirmed_transaction_cancellation_is_reversible_and_traceable(
    client, auth_context, db_session
):
    account = _account(db_session, auth_context["business_id"], opening=10000)
    tx = _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.EXPENSE,
        amount=3000,
        occurred_at=datetime.now(timezone.utc),
    )
    account.current_balance = 7000
    db_session.commit()

    response = client.post(
        f"/api/transactions/{tx.id}/cancel",
        json={"reason": "Dépense saisie par erreur"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "confirmed"
    assert response.json()["reversal_of_id"] == tx.id

    db_session.expire_all()
    refreshed = db_session.get(Transaction, tx.id)
    assert refreshed.status == TransactionStatus.CONFIRMED
    reversals = (
        db_session.query(Transaction).filter(Transaction.reversal_of_id == tx.id).all()
    )
    assert len(reversals) == 1
    assert db_session.get(FinancialAccount, account.id).current_balance == 10000
    audit = db_session.execute(
        select(AuditLog).where(AuditLog.action == "transaction.cancel")
    ).scalar_one()
    assert "Dépense saisie par erreur" in audit.metadata_json


def test_cancel_is_refused_for_sale_linked_transaction(client, auth_context, db_session):
    account = _account(db_session, auth_context["business_id"], opening=0)
    tx = _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.CREDIT_SALE,
        amount=3000,
        occurred_at=datetime.now(timezone.utc),
    )
    db_session.commit()

    response = client.post(
        f"/api/transactions/{tx.id}/cancel",
        json={"reason": "Tentative directe"},
    )
    assert response.status_code == 409
    assert "flux métier" in response.json()["detail"]


def test_whatsapp_cancel_last_operation_requires_explicit_confirmation(db_session):
    number = "+22897000333"
    # Commerçant déjà inscrit : l'inscription WhatsApp-first ne crée plus de
    # compte à la première conversation.
    get_or_create_merchant(
        db_session,
        wa_id=number,
        display_phone_number=number,
        sender_name="Awa",
        phone_number_id=None,
    )
    db_session.commit()

    def send(text: str):
        message = SimulatedInboundMessage(
            from_number=number, text=text, message_type=MessageType.TEXT
        )
        return asyncio.run(
            process_inbound_message(
                db_session, provider=_simulated_provider, payload=message
            )
        )

    send("Bonjour")
    identity = db_session.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == number)
    ).scalar_one()
    account = _account(db_session, identity.business_id, opening=10000)
    tx = _tx(
        db_session,
        identity.business_id,
        account,
        tx_type=TransactionType.EXPENSE,
        amount=3000,
        occurred_at=datetime.now(timezone.utc),
    )
    account.current_balance = 7000
    db_session.commit()

    prompt = send("annuler la dernière opération")
    # Formulation actuelle du prompt de confirmation (tutoiement).
    assert "annuler une dépense" in prompt.outbound_messages[0].body_text
    assert "3 pour annuler" in prompt.outbound_messages[0].body_text
    db_session.refresh(tx)
    assert tx.status == TransactionStatus.CONFIRMED

    confirmed = send("1")
    assert "C'est annulé" in confirmed.outbound_messages[0].body_text
    db_session.expire_all()
    assert db_session.get(Transaction, tx.id).status == TransactionStatus.CONFIRMED
    reversals = (
        db_session.query(Transaction).filter(Transaction.reversal_of_id == tx.id).all()
    )
    assert len(reversals) == 1
    assert db_session.get(FinancialAccount, account.id).current_balance == 10000


def test_whatsapp_link_code_is_hashed_single_use_and_links_verified_number(
    client, auth_context, db_session
):
    response = client.post(
        "/api/whatsapp/link-code",
        json={"business_id": auth_context["business_id"]},
    )
    assert response.status_code == 200, response.text
    code = response.json()["code"]

    stored = db_session.execute(select(WhatsAppLinkCode)).scalar_one()
    assert stored.code_hash != code
    assert len(stored.code_hash) == 64

    number = "+22897000111"
    message = SimulatedInboundMessage(
        from_number=number,
        text=f"lier {code}",
        message_type=MessageType.TEXT,
    )
    result = asyncio.run(
        process_inbound_message(db_session, provider=_simulated_provider, payload=message)
    )
    assert "Compte lié" in result.outbound_messages[0].body_text

    db_session.expire_all()
    identity = db_session.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == number)
    ).scalar_one()
    assert identity.business_id == auth_context["business_id"]
    assert db_session.get(WhatsAppLinkCode, stored.id).used_at is not None

    # Le code ne peut pas être réutilisé pour un autre numéro.
    other_number = "+22897000222"
    other_user, other_business, other_identity = get_or_create_merchant(
        db_session,
        wa_id=other_number,
        display_phone_number=other_number,
        sender_name="Kossi",
        phone_number_id=None,
    )
    db_session.commit()
    assert other_business.id != auth_context["business_id"]

    second = SimulatedInboundMessage(
        from_number=other_number,
        text=f"lier {code}",
        message_type=MessageType.TEXT,
    )
    second_result = asyncio.run(
        process_inbound_message(db_session, provider=_simulated_provider, payload=second)
    )
    assert "invalide" in second_result.outbound_messages[0].body_text.lower()
    db_session.expire_all()
    second_identity = db_session.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == other_number)
    ).scalar_one()
    assert second_identity.business_id == other_business.id
    assert second_identity.user_id == other_user.id
