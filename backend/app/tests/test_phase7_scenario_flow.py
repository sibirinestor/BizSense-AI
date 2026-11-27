def _send(client, text, number="+22897000123"):
    response = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": text},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _last_reply(data):
    return (data.get("outbound_messages") or [{}])[-1].get("body_text", "")


def test_scenario_is_recorded_once_and_matches_weekly_summary(client):
    _send(client, "Bonjour")
    for text in [
        "Vente 15 000 cash",
        "Dépense 3 000 pour transport",
        "Kossi me doit 5 000",
        "Kossi a remboursé 2 000 en cash",
    ]:
        _send(client, text)
        if text.startswith("Dépense"):
            _send(client, "cash")
        _send(client, "1")

    # Une confirmation rejouée ne doit rien créer.
    _send(client, "1")

    txs = client.get("/api/transactions").json()
    confirmed = [t for t in txs if t["status"] == "confirmed"]
    assert len(confirmed) == 4
    assert {t["type"]: t["amount"] for t in confirmed} == {
        "cash_sale": 15000,
        "expense": 3000,
        "credit_sale": 5000,
        "customer_repayment": 2000,
    }

    summary = client.get("/api/reports/weekly-summary")
    assert summary.status_code == 200, summary.text
    activity = summary.json()["activity"]
    assert activity["transaction_count"] == 4
    assert activity["sales_total"] == 20000
    assert activity["expense_total"] == 3000
    assert activity["net_treasury_delta"] == 14000


def test_new_operation_replaces_pending_clarification(client):
    _send(client, "Dépense 3 000 pour transport")

    data = _send(client, "Kossi me doit 5 000")
    assert "plusieurs montants" not in _last_reply(data).lower()

    confirmation = _send(client, "1")
    assert "enregistré" in _last_reply(confirmation).lower()

    txs = client.get("/api/transactions").json()
    confirmed = [t for t in txs if t["status"] == "confirmed"]
    assert len(confirmed) == 1
    assert confirmed[0]["type"] == "credit_sale"
    assert confirmed[0]["amount"] == 5000
