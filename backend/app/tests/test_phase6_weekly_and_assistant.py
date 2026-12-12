from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount


def _account(
    db, business_id: str, *, opening: int = 0, account_type: str = "cash"
) -> FinancialAccount:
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
    method: PaymentMethod = PaymentMethod.CASH,
    occurred_at: datetime | None = None,
):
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
        occurred_at=occurred_at or datetime.now(timezone.utc),
    )
    db.add(tx)
    db.flush()
    return tx


def test_weekly_summary_distinguishes_sales_cash_and_credit(
    client, auth_context, db_session
):
    account = _account(db_session, auth_context["business_id"], opening=5000)
    mobile = _account(
        db_session,
        auth_context["business_id"],
        opening=0,
        account_type="mobile_money",
    )
    now = datetime.now(timezone.utc)
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.CASH_SALE,
        amount=10000,
        occurred_at=now,
    )
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.CREDIT_SALE,
        amount=5000,
        occurred_at=now,
    )
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.CUSTOMER_REPAYMENT,
        amount=2000,
        occurred_at=now,
    )
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.EXPENSE,
        amount=1500,
        category="transport",
        occurred_at=now,
    )
    _tx(
        db_session,
        auth_context["business_id"],
        mobile,
        tx_type=TransactionType.STOCK_PURCHASE,
        amount=500,
        category="stock",
        method=PaymentMethod.MOBILE_MONEY,
        occurred_at=now,
    )
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.PERSONAL_WITHDRAWAL,
        amount=1000,
        occurred_at=now,
    )
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.INTERNAL_TRANSFER,
        amount=1000,
        occurred_at=now,
    )
    transfer = db_session.query(Transaction).filter_by(
        business_id=auth_context["business_id"],
        type=TransactionType.INTERNAL_TRANSFER,
    ).one()
    transfer.counter_account_id = mobile.id
    db_session.commit()

    response = client.get("/api/reports/weekly-summary")
    assert response.status_code == 200, response.text
    body = response.json()
    activity = body["activity"]
    assert activity["sales_total"] == 15000
    assert activity["cash_sales_total"] == 10000
    assert activity["credit_sales_total"] == 5000
    assert activity["repayments_total"] == 2000
    assert activity["expense_total"] == 1500
    assert activity["stock_purchase_total"] == 500
    assert activity["personal_withdrawal_total"] == 1000
    # Le transfert interne de 1 000 est neutre : ni encaissement ni dépense.
    assert activity["inflow_total"] == 12000
    assert activity["outflow_total"] == 3000
    assert activity["net_treasury_delta"] == 9000
    balances = {a["account_type"]: a["theoretical_balance"] for a in body["accounts"]}
    assert balances["cash"] == 13500
    assert balances["mobile_money"] == 500
    assert "bénéfice" in body["statement"]


def test_weekly_summary_is_isolated_and_validates_period(
    raw_client, auth_context, db_session
):
    from app.tests.conftest import register_user

    other = register_user(raw_client, email="weekly-other@example.com")
    account = _account(db_session, auth_context["business_id"], opening=1000)
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.CASH_SALE,
        amount=4000,
    )
    db_session.commit()

    own = raw_client.get("/api/reports/weekly-summary", headers=auth_context["headers"])
    assert own.status_code == 200
    assert own.json()["activity"]["sales_total"] == 4000

    other_summary = raw_client.get(
        "/api/reports/weekly-summary", headers=other["headers"]
    )
    assert other_summary.status_code == 200
    assert other_summary.json()["activity"]["sales_total"] == 0

    invalid = raw_client.get(
        "/api/reports/weekly-summary",
        params={"week_start": "not-a-date"},
        headers=auth_context["headers"],
    )
    assert invalid.status_code == 422


def test_assistant_answers_sales_question_with_real_data(
    client, auth_context, db_session
):
    account = _account(db_session, auth_context["business_id"], opening=0)
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.CASH_SALE,
        amount=12500,
    )
    db_session.commit()

    number = "+22873000001"
    client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "Bonjour"},
    )
    response = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "Combien ai-je vendu cette semaine ?"},
    )
    assert response.status_code == 200, response.text
    reply = response.json()["outbound_messages"][0]["body_text"]
    assert "Ventes enregistrées" in reply
    assert "12 500 FCFA" in reply
    assert response.json()["state"] == "idle"


def test_assistant_answers_balance_and_why_questions(client, auth_context, db_session):
    account = _account(db_session, auth_context["business_id"], opening=5000)
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.EXPENSE,
        amount=1500,
        category="transport",
    )
    db_session.commit()

    number = "+22873000002"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})

    balance = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "Quel est mon solde ?"},
    )
    assert balance.status_code == 200
    assert "argent attendu" in balance.json()["outbound_messages"][0]["body_text"].lower()

    why = client.post(
        "/api/simulate/whatsapp",
        json={
            "from_number": number,
            "text": "Pourquoi mon argent a-t-il diminué cette semaine ?",
        },
    )
    assert why.status_code == 200
    reply = why.json()["outbound_messages"][0]["body_text"]
    assert "Décaissements" in reply
    assert "transport" in reply


def test_non_question_message_still_goes_through_operation_pipeline(client):
    number = "+22873000003"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})
    response = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "J'ai payé 3 000 FCFA pour le transport en espèces."},
    )
    assert response.status_code == 200
    assert response.json()["state"] == "awaiting_transaction_confirmation"


def test_bare_consultation_words_are_understood(client, auth_context, db_session):
    """« Bilan », « Journée », « Solde » seuls = demandes de consultation."""
    from app.services.message_processor import _looks_like_consultation

    account = _account(db_session, auth_context["business_id"], opening=5000)
    _tx(
        db_session,
        auth_context["business_id"],
        account,
        tx_type=TransactionType.CASH_SALE,
        amount=15000,
        category="vente",
    )
    db_session.commit()

    for word in ("Bilan", "Journée", "Solde"):
        assert _looks_like_consultation(word) is True

    number = "+22873000004"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})

    for word, expected in (
        # REG-M5 (lot 2) : « Bilan » nu = bilan du jour (plus de collision semaine).
        ("Bilan", "Bilan du"),
        ("Journée", "Bilan du"),
        ("Solde", "argent attendu"),
    ):
        response = client.post(
            "/api/simulate/whatsapp", json={"from_number": number, "text": word}
        )
        assert response.status_code == 200
        reply = response.json()["outbound_messages"][0]["body_text"]
        assert "pas bien compris" not in reply.lower()
        assert expected.lower() in reply.lower()


def test_health_message_no_duplicate_account_label_or_empty_evolution(
    client, auth_context, db_session
):
    """Compte Mobile Money négatif : pas de « Mobile Money (Mobile Money) »,
    et pas de comparaison détaillée contre une semaine précédente vide."""
    mobile = _account(
        db_session,
        auth_context["business_id"],
        opening=0,
        account_type="mobile_money",
    )
    _tx(
        db_session,
        auth_context["business_id"],
        mobile,
        tx_type=TransactionType.EXPENSE,
        amount=20500,
        category="transport",
        method=PaymentMethod.MOBILE_MONEY,
    )
    db_session.commit()

    number = "+22873000005"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})
    response = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "Comment se porte mon commerce ?"},
    )
    assert response.status_code == 200
    reply = response.json()["outbound_messages"][0]["body_text"]
    assert "Mobile Money (Mobile Money)" not in reply
    assert "argent attendu -20 500 FCFA" in reply
    assert "Pas encore de période précédente pour comparer" in reply
    assert "pourcentage non calculable" not in reply
