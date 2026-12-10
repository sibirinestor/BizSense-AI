"""Régressions terrain — correctifs issus de l'audit Field Intelligence.

Aucun appel réseau, aucun LLM, aucune donnée réelle. Les scénarios sont
synthétiques et vérifient des garanties de sûreté, pas une validation terrain.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models.catalog import Product
from app.models.finance import Transaction
from app.services.assistant_insights import answer_business_question
from app.services.transaction_extraction import DeterministicTransactionExtractor

NOW = datetime(2026, 12, 10, 10, 0, tzinfo=ZoneInfo("Africa/Lome"))


def _extract(text: str):
    return DeterministicTransactionExtractor(default_timezone="Africa/Lome").extract(
        text, now=NOW
    )


def _sim(client, number: str, text: str):
    return client.post(
        "/api/simulate/whatsapp", json={"from_number": number, "text": text}
    )


def _body(response) -> str:
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def test_merchant_explicit_line_total_and_unit_price_are_reconciled():
    from app.ai.sale_extraction import parse_product_phrase

    line = parse_product_phrase(
        "J'ai vendu 2 sacs à 18 000 pour 36 000 cash."
    )
    assert line is not None
    assert line.quantity == 2
    assert line.line_total == 36000
    assert not line.price_ambiguous
    # Le produit n'est pas pollué par le prix unitaire.
    assert line.product_text.strip() == "sacs", line.product_text


def test_sale_total_vs_unit_price_conversation_records_explicit_total(
    client, db_session, auth_context
):
    number = "+22879993001"
    _sim(client, number, "Bonjour")
    first = _sim(
        client, number, "J'ai vendu 2 sacs à 18 000 pour 36 000 cash."
    )
    assert first.json()["state"] == "awaiting_sale_confirmation", _body(first)
    confirm = _sim(client, number, "1")
    assert confirm.json()["state"] == "idle", _body(confirm)

    transactions = db_session.execute(select(Transaction)).scalars().all()
    sales = [t for t in transactions if t.type.value == "cash_sale"]
    assert len(sales) == 1
    assert sales[0].amount == 36000
    assert not any(t.amount == 18000 for t in transactions), [
        (t.type.value, t.amount) for t in transactions
    ]


def test_merchant_explicit_line_total_without_payment_suffix():
    from app.ai.sale_extraction import parse_product_phrase

    line = parse_product_phrase("2 sacs à 18 000 pour 36 000")
    assert line is not None
    assert line.line_total == 36000


# ---------------------------------------------------------------------------
# 1. « om » ne doit plus capter commerçant / tomates / complété
# ---------------------------------------------------------------------------


def test_cash_payment_is_not_overridden_by_om_substring():
    for text in (
        "J'ai payé 5 000 au commerçant cash.",
        "J'ai acheté 3 000 de tomates cash.",
        "J'ai payé 2 000 à l'homme cash.",
        "J'ai payé 1 000 pour le nom commercial cash.",
    ):
        result = _extract(text)
        assert result.operations, (text, result.errors)
        op = result.operations[0]
        assert op.transaction_type.value == "expense", text
        assert op.amount in {5000, 3000, 2000, 1000}, text
        assert op.payment_method.value == "cash", text


def test_om_substring_does_not_invent_mobile_money_on_repayment():
    result = _extract("Il a complété les 5 000 qu'il me devait.")
    assert result.operations, result.errors
    op = result.operations[0]
    assert op.transaction_type.value == "customer_repayment"
    assert op.amount == 5000
    assert op.payment_method.value == "unknown"
    assert result.needs_clarification is True


def test_real_mobile_money_tokens_still_match():
    for text, expected in (
        ("J'ai payé 5 000 sur Orange Money.", "expense"),
        ("J'ai vendu 7 500 sur TMoney.", "mobile_money_sale"),
        ("J'ai vendu 7 500 sur Flooz.", "mobile_money_sale"),
        ("J'ai payé 2 000 via OM.", "expense"),
    ):
        result = _extract(text)
        assert result.operations, (text, result.errors)
        op = result.operations[0]
        assert op.transaction_type.value == expected, text
        assert op.payment_method.value == "mobile_money", text


def test_multi_operation_outgoing_refund_keeps_outgoing_direction():
    for text, expected in (
        (
            "J'ai vendu 25 000 cash et remboursé 5 000 à un client.",
            [
                ("cash_sale", 25000),
                ("expense", 5000),
            ],
        ),
        (
            "J'ai encaissé 15 000 cash, payé 3 000 de transport et remboursé 2 000 à Koffi.",
            [
                ("cash_sale", 15000),
                ("expense", 3000),
                ("expense", 2000),
            ],
        ),
    ):
        result = _extract(text)
        assert [
            (op.transaction_type.value, op.amount) for op in result.operations
        ] == expected, (text, result.operations, result.errors)
        assert all(
            op.transaction_type.value != "customer_repayment"
            for op in result.operations
        ), text
        assert all(
            op.category != "remboursement_client" for op in result.operations
        ), text


def test_incoming_refund_variants_remain_customer_repayments():
    for text in (
        "Koffi m'a remboursé 5 000 en cash.",
        "Remboursement de Koffi 5 000 cash.",
        "Koffi m'a remis 5 000 pour ce qu'il me devait cash.",
    ):
        result = _extract(text)
        assert result.operations, (text, result.errors)
        assert result.operations[0].transaction_type.value == "customer_repayment", (
            text,
            result.operations,
        )


# ---------------------------------------------------------------------------
# 2. Paiement partiel client : jamais une dépense, jamais un faux client
# ---------------------------------------------------------------------------


def test_client_partial_payment_never_becomes_an_expense_or_fake_customer():
    for text in (
        "Le client n'a payé que 15 000.",
        "En fait, le client n'a payé que 15 000.",
        "Koffi n'a payé que 15 000.",
        "Le gars a payé une partie.",
    ):
        result = _extract(text)
        assert result.operations == [], (text, result.operations)
        assert result.needs_clarification is True, text
        assert "ambiguous_client_payment" in result.errors, text
        assert "remboursement" in (result.clarification_question or "").lower()
        assert "vente" in (result.clarification_question or "").lower()


def test_explicit_debt_reference_still_routes_to_repayment():
    result = _extract("Le client n'a payé que 15 000 sur sa dette.")
    assert result.operations, result.errors
    op = result.operations[0]
    assert op.transaction_type.value == "customer_repayment"
    assert op.amount == 15000
    assert "ambiguous_client_payment" not in result.errors


def test_merchant_expense_is_not_blocked_by_client_payment_guard():
    result = _extract("J'ai payé 5 000 au commerçant.")
    assert result.operations, result.errors
    assert result.operations[0].transaction_type.value == "expense"
    assert result.operations[0].amount == 5000


# ---------------------------------------------------------------------------
# 3. Correction d'une vente : le montant payé ne remplace pas le total
# ---------------------------------------------------------------------------


def test_partial_payment_phrase_does_not_rewrite_pending_sale_total(
    client, db_session, auth_context
):
    number = "+22879991001"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 25 000 cash.")

    response = _sim(client, number, "En fait, le client n'a payé que 15 000.")
    body = _body(response)
    assert "paiement partiel" in body.lower() or "ne remplace pas" in body.lower()
    assert response.json()["state"] == "awaiting_transaction_correction"

    # Confirmer sans correction explicite doit conserver le total de 25 000.
    _sim(client, number, "1")
    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert len(transactions) == 1
    assert transactions[0].amount == 25000
    assert transactions[0].type.value == "cash_sale"


def test_client_paid_amount_correction_does_not_rewrite_sale_total(
    client, db_session, auth_context
):
    number = "+22879994001"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 20 000 cash.")
    _sim(client, number, "2")
    response = _sim(client, number, "En fait le client a payé 15 000, pas 20 000.")
    assert response.json()["state"] == "awaiting_transaction_correction", _body(response)
    assert "paiement partiel" in _body(response).lower()

    _sim(client, number, "1")
    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert len(transactions) == 1
    assert transactions[0].amount == 20000, transactions[0].amount


def test_explicit_amount_correction_still_works(client, db_session, auth_context):
    number = "+22879991002"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 25 000 cash.")
    response = _sim(client, number, "montant 15000")
    assert "15 000" in _body(response)
    _sim(client, number, "1")
    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert len(transactions) == 1
    assert transactions[0].amount == 15000


def test_classic_amount_correction_still_works(client, db_session, auth_context):
    number = "+22879991003"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 25 000 cash.")
    response = _sim(client, number, "Non, ce n'était pas 25 000, mais 20 000.")
    assert "20 000" in _body(response)
    _sim(client, number, "1")
    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert len(transactions) == 1
    assert transactions[0].amount == 20000


# ---------------------------------------------------------------------------
# 4. Annulations naturelles
# ---------------------------------------------------------------------------


def test_natural_cancellation_cancels_pending_operation(
    client, db_session, auth_context
):
    number = "+22879991004"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 25 000 cash.")
    response = _sim(client, number, "Annule ce que je viens de dire.")
    body = _body(response)
    assert "annul" in body.lower()
    assert response.json()["state"] == "idle"
    assert db_session.execute(select(Transaction)).scalars().all() == []


def test_short_natural_cancellation_cancels_pending_operation(
    client, db_session, auth_context
):
    number = "+22879991005"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 25 000 cash.")
    response = _sim(client, number, "Annule.")
    assert "annul" in _body(response).lower()
    assert response.json()["state"] == "idle"


def test_confirmed_natural_cancellation_uses_reversal_not_delete(
    client, db_session, auth_context
):
    number = "+22879991006"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 25 000 cash.")
    confirm = _sim(client, number, "1")
    assert confirm.json()["state"] == "idle", _body(confirm)
    assert len(db_session.execute(select(Transaction)).scalars().all()) == 1

    cancellation = _sim(client, number, "Annule la dernière opération.")
    assert cancellation.json()["state"] == "awaiting_transaction_confirmation", _body(
        cancellation
    )
    done = _sim(client, number, "1")
    assert "annul" in _body(done).lower(), _body(done)
    rows = db_session.execute(select(Transaction)).scalars().all()
    assert len(rows) == 2, [(t.type.value, t.amount) for t in rows]
    originals = [t for t in rows if t.reversal_of_id is None]
    reversals = [t for t in rows if t.reversal_of_id is not None]
    assert len(originals) == len(reversals) == 1
    assert reversals[0].reversal_of_id == originals[0].id
    assert originals[0].amount == reversals[0].amount == 25000


# ---------------------------------------------------------------------------
# 5. Solde vs stock
# ---------------------------------------------------------------------------


def test_balance_question_is_not_hijacked_by_stock(
    db_session, auth_context
):
    business_id = auth_context["business_id"]
    db_session.add(
        Product(
            business_id=business_id,
            name="Riz",
            normalized_name="riz",
            unit="sac",
            sale_price=4800,
            track_stock=True,
            quantity=Decimal("12"),
        )
    )
    db_session.flush()

    for text in (
        "Il me reste combien réellement ?",
        "Il me reste combien ?",
        "Combien il me reste ?",
    ):
        answer = answer_business_question(
            db_session, business_id=business_id, text=text
        )
        assert answer, text
        lowered = answer.lower()
        assert "stock actuel" not in lowered, (text, answer)
        assert "stock des produits" not in lowered, (text, answer)
        assert (
            "compte financier" in lowered
            or "argent attendu" in lowered
            or "solde" in lowered
        ), (text, answer)


def test_explicit_stock_question_still_returns_stock(db_session, auth_context):
    business_id = auth_context["business_id"]
    db_session.add(
        Product(
            business_id=business_id,
            name="Riz",
            normalized_name="riz",
            unit="sac",
            sale_price=4800,
            track_stock=True,
            quantity=Decimal("12"),
        )
    )
    db_session.flush()

    answer = answer_business_question(
        db_session, business_id=business_id, text="Combien de riz me reste-t-il ?"
    )
    assert answer
    assert "Stock actuel" in answer
    assert "Riz" in answer
    assert "12" in answer


def test_plain_balance_question_still_returns_balance(db_session, auth_context):
    business_id = auth_context["business_id"]
    db_session.add(
        Product(
            business_id=business_id,
            name="Riz",
            normalized_name="riz",
            unit="sac",
            sale_price=4800,
            track_stock=True,
            quantity=Decimal("12"),
        )
    )
    db_session.flush()

    answer = answer_business_question(
        db_session, business_id=business_id, text="Quel est mon solde ?"
    )
    assert answer
    assert "Stock" not in answer
    assert "compte financier" in answer.lower() or "argent attendu" in answer.lower()
