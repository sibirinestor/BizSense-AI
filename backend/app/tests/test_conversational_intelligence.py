def _sim(client, number, text):
    return client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})


def test_social_greeting_does_not_trigger_financial_report(client):
    number = "+22879000001"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "Comment tu vas ?")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "ça va bien" in body or "ca va bien" in body
    assert "confirmer" not in body


def test_repeated_voice_transcription_becomes_one_stock_purchase(client):
    number = "+22879000002"
    _sim(client, number, "Bonjour")
    r = _sim(
        client,
        number,
        "J'ai j'ai payé j'ai payé trois trois sachets, trois stocks de riz et le tout me fait 100000 francs.",
    )
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "achat de stock" in body or "stock" in body
    assert "cash" in body or "mobile money" in body
    assert "plusieurs" not in body


def test_simple_sale_with_missing_payment_asks_payment(client):
    number = "+22879000003"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "J'ai vendu 20 000 aujourd'hui.")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "cash" in body or "mobile money" in body
