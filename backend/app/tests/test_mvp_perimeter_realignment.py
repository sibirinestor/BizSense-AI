"""Réalignement MVP : « Comprendre mon argent en une semaine ».

Ce module vérifie le périmètre **officiel** du MVP, de bout en bout et via les
endpoints publics :

* les huit opérations du périmètre (vente espèces, vente Mobile Money, vente à
  crédit, remboursement client, dépense, frais Mobile Money, retrait personnel,
  transfert interne) ;
* une semaine complète d'activité fictive, puis une semaine partielle ;
* l'absence d'écriture avant confirmation par l'assistant ;
* l'isolation entre deux commerces ;
* l'absence d'exposition API du lot Stock & Fournisseurs (0026), conservé hors
  MVP.

Aucune donnée de production n'est utilisée : tout est créé par les fixtures.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from app.main import app
from app.services.weekly_summary_service import week_bounds

UTC = timezone.utc


def _previous_week() -> tuple[date, date]:
    start, _ = week_bounds()
    start = start - timedelta(days=7)
    return start, start + timedelta(days=6)


def _at(day: date, hour: int = 12) -> str:
    return datetime.combine(day, time(hour=hour), tzinfo=UTC).isoformat()


def _account(client, *, kind: str, opening: int, effective_at: datetime) -> dict:
    response = client.post(
        "/api/financial-accounts",
        json={
            "account_type": kind,
            "opening_balance": opening,
            "opening_balance_effective_at": effective_at.isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _tx(client, key: str, **payload):
    response = client.post(
        "/api/transactions", json=payload, headers={"Idempotency-Key": key}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _close(client, account_id: str, close_date: date, declared: int, key: str):
    response = client.post(
        "/api/reconciliations",
        json={
            "account_id": account_id,
            "close_date": close_date.isoformat(),
            "declared_balance": declared,
        },
        headers={"Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _summary(client, start: date) -> dict:
    response = client.get(
        "/api/reports/weekly-summary", params={"week_start": start.isoformat()}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _sim(client, number: str, text: str):
    return client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})


def _reply(response) -> str:
    assert response.status_code == 200, response.text
    return response.json()["outbound_messages"][0]["body_text"]


def _run_week(client, business_headers: dict) -> tuple[dict, dict]:
    """Joue une semaine complète fictive et retourne (résumé, comptes)."""
    start, end = _previous_week()
    cash = _account(
        client,
        kind="cash",
        opening=50_000,
        effective_at=datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC),
    )
    momo = _account(
        client,
        kind="mobile_money",
        opening=20_000,
        effective_at=datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC),
    )

    day = lambda offset: start + timedelta(days=offset)  # noqa: E731

    _tx(
        client,
        "week-cash-sale-1",
        transaction_type="cash_sale",
        amount=15_000,
        payment_method="cash",
        description="Vente du lundi",
        occurred_at=_at(day(0), 9),
    )
    _tx(
        client,
        "week-expense-1",
        transaction_type="expense",
        amount=3_000,
        payment_method="cash",
        category="transport",
        description="Transport",
        occurred_at=_at(day(0), 10),
    )
    _tx(
        client,
        "week-momo-sale-1",
        transaction_type="mobile_money_sale",
        amount=8_000,
        payment_method="mobile_money",
        description="Vente TMoney",
        occurred_at=_at(day(1), 9),
    )
    # Frais Mobile Money : dépense payée depuis le compte Mobile Money.
    _tx(
        client,
        "week-momo-fee-1",
        transaction_type="expense",
        amount=200,
        payment_method="mobile_money",
        category="frais mobile money",
        description="Frais de retrait TMoney",
        occurred_at=_at(day(1), 10),
    )

    customer = client.post("/api/customers", json={"name": "Awa Client"})
    assert customer.status_code == 201, customer.text
    customer_sale = client.post(
        "/api/sales",
        json={
            "customer_id": customer.json()["id"],
            "sale_date": _at(day(2), 11),
            "lines": [{"description": "Crédit Awa", "quantity": 1, "unit_price": 12_000}],
            "amount_paid": 0,
            "currency": "XOF",
        },
    )
    assert customer_sale.status_code == 201, customer_sale.text
    assert customer_sale.json()["amount_due"] == 12_000
    confirm = client.post(f"/api/sales/{customer_sale.json()['id']}/confirm", json={})
    assert confirm.status_code == 200, confirm.text
    receivables = client.get("/api/receivables").json()
    receivable = next(r for r in receivables if r["customer_name"] == "Awa Client")
    assert receivable["outstanding_amount"] == 12_000

    repayment = client.post(
        f"/api/receivables/{receivable['id']}/repayments",
        json={"amount": 12_000, "payment_method": "cash", "occurred_at": _at(day(3), 10)},
        headers={"Idempotency-Key": "week-repayment-1"},
    )
    assert repayment.status_code == 201, repayment.text

    _tx(
        client,
        "week-withdrawal-1",
        transaction_type="personal_withdrawal",
        amount=5_000,
        payment_method="cash",
        description="Retrait personnel",
        occurred_at=_at(day(4), 18),
    )
    transfer = _tx(
        client,
        "week-transfer-1",
        transaction_type="internal_transfer",
        amount=10_000,
        payment_method="cash",
        source_account="cash",
        destination_account="mobile_money",
        description="Alimentation Mobile Money",
        occurred_at=_at(day(5), 9),
    )
    assert transfer["type"] == "internal_transfer"
    assert transfer["amount"] == 10_000
    _tx(
        client,
        "week-cash-sale-2",
        transaction_type="cash_sale",
        amount=4_000,
        payment_method="cash",
        description="Vente du dimanche",
        occurred_at=_at(day(6), 9),
    )
    _tx(
        client,
        "week-expense-2",
        transaction_type="expense",
        amount=1_000,
        payment_method="cash",
        category="fournitures",
        description="Sachets",
        occurred_at=_at(day(6), 10),
    )

    accounts = {item["id"]: item for item in client.get("/api/financial-accounts").json()}
    by_type = {item["account_type"]: item for item in accounts.values()}
    summary = _summary(client, start)
    # ``theoretical_balance`` porte l'argent attendu calculé par le backend.
    expected = {item["account_type"]: item["theoretical_balance"] for item in summary["accounts"]}

    # Les soldes réels déclarés égalent les soldes attendus : l'écart doit être nul.
    _close(client, by_type["cash"]["id"], end, expected["cash"], "week-close-cash")
    _close(
        client, by_type["mobile_money"]["id"], end, expected["mobile_money"], "week-close-momo"
    )
    summary = _summary(client, start)
    return summary, {"cash": cash, "momo": momo, "expected": expected}


def test_official_week_is_balanced_and_complete(client, auth_context):
    summary, _ = _run_week(client, auth_context["headers"])

    assert summary["expected_cash_total"] == 99_800
    assert summary["expected_cash_period_delta"] == 29_800
    expected_by_type = {item["account_type"]: item["theoretical_balance"] for item in summary["accounts"]}
    assert expected_by_type == {"cash": 62_000, "mobile_money": 37_800}
    assert summary["declared_cash_total"] == 99_800
    assert summary["gap_total"] == 0
    assert summary["quality"]["status"] == "COMPLET"
    assert summary["quality"]["missing_days"] == []

    # Le total de trésorerie est la somme des deux comptes, transfert compris.
    assert summary["opening_balance_total"] == 70_000
    assert summary["collected_sales_total"] == 27_000  # ventes encaissées seulement
    assert summary["repayments_received_total"] == 12_000
    assert summary["expenses_total"] == 4_000
    # Les frais Mobile Money sont suivis séparément des dépenses courantes.
    assert summary["mobile_money_fees_total"] == 200
    assert summary["personal_withdrawals_total"] == 5_000
    assert summary["receivables"]["total_outstanding"] == 0
    assert summary["quality"]["explanation"]

    # La vente à crédit n'a jamais augmenté l'argent disponible.
    assert summary["expected_cash_total"] != summary["opening_balance_total"] + 12_000

    # Contrat WeeklyAccount : les champs canoniques et les alias historiques
    # portent toujours exactement les mêmes valeurs.
    for account in summary["accounts"]:
        assert account["expected_balance"] == account["theoretical_balance"]
        assert account["gap"] == account["difference"]
        assert account["declared_balance"] is not None
        assert account["gap"] == account["declared_balance"] - account["expected_balance"]
    for item in summary["account_gaps"]:
        assert item["gap"] == item["declared_balance"] - item["expected_balance"]


def test_internal_transfer_never_changes_total_treasury(client, auth_context):
    start, _ = _previous_week()
    _account(
        client,
        kind="cash",
        opening=30_000,
        effective_at=datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC),
    )
    _account(
        client,
        kind="mobile_money",
        opening=10_000,
        effective_at=datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC),
    )
    before = _summary(client, start)
    _tx(
        client,
        "transfer-only",
        transaction_type="internal_transfer",
        amount=7_500,
        payment_method="cash",
        source_account="cash",
        destination_account="mobile_money",
        occurred_at=_at(start, 9),
    )
    after = _summary(client, start)
    assert after["expected_cash_total"] == before["expected_cash_total"] == 40_000
    assert after["expected_cash_period_delta"] == 0


def test_incomplete_week_is_reported_as_partial_not_exact(client, auth_context):
    start, end = _previous_week()
    cash = _account(
        client,
        kind="cash",
        opening=10_000,
        effective_at=datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC),
    )
    _tx(
        client,
        "partial-expense",
        transaction_type="expense",
        amount=1_000,
        payment_method="cash",
        category="transport",
        description="Taxi",
        occurred_at=_at(start, 9),
    )
    _close(client, cash["id"], end, 9_000, "partial-close")

    summary = _summary(client, start)
    assert summary["quality"]["status"] == "PARTIEL"
    assert len(summary["quality"]["missing_days"]) == 6
    assert "partiel" in summary["quality"]["explanation"].lower()


def test_weekly_account_contract_stays_consistent_without_declaration(client, auth_context):
    start = _previous_week()[0]
    _account(
        client,
        kind="cash",
        opening=10_000,
        effective_at=datetime.combine(start - timedelta(days=1), time.min, tzinfo=UTC),
    )
    _tx(
        client,
        "undeclared-expense",
        transaction_type="expense",
        amount=1_000,
        payment_method="cash",
        category="transport",
        description="Taxi",
        occurred_at=_at(start, 9),
    )

    summary = _summary(client, start)
    assert len(summary["accounts"]) == 1
    account = summary["accounts"][0]

    # Argent attendu : même valeur dans les deux champs.
    assert account["expected_balance"] == account["theoretical_balance"] == 9_000
    # Sans déclaration, l'écart reste inconnu (None) et non zéro.
    assert account["declared_balance"] is None
    assert account["gap"] is None
    assert account["difference"] is None
    assert summary["declared_cash_total"] is None
    assert summary["gap_total"] is None
    assert summary["quality"]["status"] != "COMPLET"


def test_assistant_requires_confirmation_before_any_write(client):
    number = "+22875000101"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "J'ai vendu 5 000 FCFA en espèces.")
    body = _reply(response).lower()
    assert "confirmer" in body
    assert response.json()["state"] == "awaiting_transaction_confirmation"
    assert client.get("/api/transactions").json() == []

    confirmed = _sim(client, number, "Confirmer")
    assert confirmed.status_code == 200, confirmed.text
    transactions = client.get("/api/transactions").json()
    assert len(transactions) == 1
    assert transactions[0]["type"] == "cash_sale"
    assert transactions[0]["amount"] == 5_000


def test_assistant_understands_official_operations(client):
    number = "+22875000102"
    _sim(client, number, "Bonjour")
    cases = [
        ("J'ai reçu 20 000 sur TMoney.", "mobile_money_sale", 20_000),
        ("J'ai dépensé 3 000 FCFA pour le transport.", "expense", 3_000),
        (
            "J'ai pris 5 000 FCFA dans la caisse pour mes besoins personnels.",
            "personal_withdrawal",
            5_000,
        ),
        (
            "J'ai transféré 15 000 de ma caisse vers mon Mobile Money.",
            "internal_transfer",
            15_000,
        ),
    ]
    for text, expected_type, expected_amount in cases:
        preview = _sim(client, number, text)
        if preview.json()["state"] == "awaiting_clarification":
            # L'assistant demande le moyen de paiement manquant, jamais le montant.
            preview = _sim(client, number, "cash")
        assert preview.json()["state"] == "awaiting_transaction_confirmation", text
        _sim(client, number, "Confirmer")

    transactions = client.get("/api/transactions").json()
    seen = {(tx["type"], tx["amount"]) for tx in transactions}
    for _text, expected_type, expected_amount in cases:
        assert (expected_type, expected_amount) in seen, _text

    transfer = next(tx for tx in transactions if tx["type"] == "internal_transfer")
    assert transfer["amount"] == 15_000
    assert transfer["account_id"]
    # Le compte destination est distinct du compte source.
    assert transfer["counter_account_id"] != transfer["account_id"]

    balance_question = _sim(client, number, "Combien devrais-je avoir actuellement ?")
    answer = _reply(balance_question)
    assert "FCFA" in answer

    why_question = _sim(client, number, "Pourquoi mon argent a diminué cette semaine ?")
    assert why_question.status_code == 200
    assert _reply(why_question)


def test_assistant_repayment_phrase_links_the_open_receivable(client):
    number = "+22875000103"
    _sim(client, number, "Bonjour")
    customer = client.post("/api/customers", json={"name": "Koffi"})
    assert customer.status_code == 201, customer.text
    sale = client.post(
        "/api/sales",
        json={
            "customer_id": customer.json()["id"],
            "lines": [{"description": "Crédit Koffi", "quantity": 1, "unit_price": 10_000}],
            "amount_paid": 0,
            "currency": "XOF",
        },
    )
    assert sale.status_code == 201, sale.text
    client.post(f"/api/sales/{sale.json()['id']}/confirm", json={})

    preview = _sim(client, number, "Koffi m'a remboursé 10 000 FCFA.")
    assert preview.json()["state"] == "awaiting_clarification", preview.text
    # L'assistant demande d'abord le nom du client, puis le moyen de paiement.
    preview = _sim(client, number, "Koffi")
    assert preview.json()["state"] == "awaiting_clarification", preview.text
    preview = _sim(client, number, "cash")
    assert preview.json()["state"] == "awaiting_transaction_confirmation", preview.text
    _sim(client, number, "Confirmer")

    receivables = client.get("/api/receivables").json()
    assert receivables[0]["outstanding_amount"] == 0
    transactions = client.get("/api/transactions").json()
    assert any(tx["type"] == "customer_repayment" for tx in transactions)


def test_two_businesses_stay_isolated(client, raw_client):
    _tx(
        client,
        "isolation-sale",
        transaction_type="cash_sale",
        amount=9_000,
        payment_method="cash",
        description="Vente boutique A",
        occurred_at=_at(date.today(), 9),
    )
    other = raw_client.post(
        "/api/auth/register",
        json={
            "email": "other@example.com",
            "password": "Password123!",
            "business_name": "Boutique B",
            "accept_terms": True,
        },
    )
    assert other.status_code == 200, other.text
    other_token = other.json()["access_token"]
    if other.json().get("verification_token"):
        verified = raw_client.post(
            "/api/auth/verify", json={"token": other.json()["verification_token"]}
        )
        assert verified.status_code == 200, verified.text
        login = raw_client.post(
            "/api/auth/login",
            json={"email": "other@example.com", "password": "Password123!"},
        )
        assert login.status_code == 200, login.text
        other_token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {other_token}"}

    assert raw_client.get("/api/transactions", headers=headers).json() == []
    assert raw_client.get("/api/receivables", headers=headers).json() == []
    assert raw_client.get("/api/financial-accounts", headers=headers).json() == []
    start, _ = week_bounds()
    summary = raw_client.get(
        "/api/reports/weekly-summary",
        params={"week_start": start.isoformat()},
        headers=headers,
    ).json()
    assert summary["collected_sales_total"] == 0


def test_stock_and_suppliers_lot_is_not_exposed_by_the_mvp_api():
    # FastAPI récent expose aussi des routeurs inclus sans attribut `path`.
    paths = {route.path for route in app.routes if getattr(route, "path", None)}
    assert not [path for path in paths if "supplier" in path]
    assert not [path for path in paths if "stock" in path]

    # Les fichiers du lot 0026 restent présents : travail préservé, hors MVP.
    from app.models.stock import StockMovement  # noqa: F401
    from app.models.suppliers import Supplier, SupplierDebt, SupplierDebtPayment  # noqa: F401
