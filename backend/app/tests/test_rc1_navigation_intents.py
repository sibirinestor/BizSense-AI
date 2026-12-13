"""§3.4 — intentions de navigation : liens profonds déterministes.

« Donne-moi le lien de mon dashboard », « Ouvre mon stock/catalogue »,
« Comment importer un fichier ? » ne doivent ni être rejetés hors domaine
ni avalés comme des opérations. Les questions de stock chiffrées
(« combien me reste-t-il ») restent des consultations, pas des liens.
"""

from app.services.message_processor import _dashboard_base_url


def _sim(client, number: str, text: str):
    return client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})


def _body(response) -> str:
    assert response.status_code == 200, response.text
    return "\n".join(
        m["body_text"] for m in response.json()["outbound_messages"] if m.get("body_text")
    )


def test_dashboard_link_intent(client):
    number = "+22876120001"
    _sim(client, number, "Bonjour")
    body = _body(_sim(client, number, "Donne-moi le lien de mon dashboard"))
    assert "bizsense-ai.pages.dev" in body.lower()
    assert client.get("/api/transactions").json() == []


def test_open_stock_and_catalogue_intents(client):
    number = "+22876120002"
    _sim(client, number, "Bonjour")
    stock = _body(_sim(client, number, "Ouvre mon stock"))
    assert "/#/catalogue" in stock
    catalogue = _body(_sim(client, number, "Montre-moi le catalogue"))
    assert "/#/catalogue" in catalogue
    assert client.get("/api/transactions").json() == []


def test_how_to_import_intent(client):
    number = "+22876120003"
    _sim(client, number, "Bonjour")
    body = _body(_sim(client, number, "Comment importer un fichier ?"))
    assert "/#/documents" in body
    assert "csv" in body.lower()


def test_stock_quantity_question_is_not_hijacked_by_navigation(client):
    # « Combien me reste-t-il ? » sans verbe de navigation = consultation
    # stock (pas un simple lien) : la réponse ne doit pas être le lien sec.
    number = "+22876120004"
    _sim(client, number, "Bonjour")
    body = _body(_sim(client, number, "Combien de sacs de riz me reste-t-il ?"))
    assert "/#/catalogue" not in body


def test_dashboard_base_url_prefers_configured_frontend():
    # Défaut de test (localhost non configuré en prod) -> repli pages.dev
    # historique du handler de lien existant ; jamais de localhost en prod.
    base = _dashboard_base_url()
    assert base.startswith("http")
    assert "localhost" not in base
