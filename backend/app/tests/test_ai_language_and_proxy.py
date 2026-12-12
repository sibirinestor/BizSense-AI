"""Non-régression de la fondation conversationnelle.

Couvre les commandes de langue, la persistance de préférence et l'exemption
des chemins Meta dans le middleware proxy. Aucun appel réseau, aucun secret.
"""

from __future__ import annotations

from sqlalchemy import select

from app.ai.assistant_language import detect_language_command
from app.main import _is_proxy_exempt_path
from app.models.merchant import User, WhatsAppIdentity


def _sim(client, number: str, text: str):
    return client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": text},
    )


def _user_for_number(db, number: str) -> User | None:
    db.expire_all()
    identity = db.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == number)
    ).scalars().first()
    return db.get(User, identity.user_id) if identity else None


def test_language_detection_requires_a_whole_explicit_command():
    command = detect_language_command("Switch to English.")
    assert command is not None
    assert command.locale == "en"

    # Une opération qui contient le mot « anglais » ne doit pas être détournée.
    assert detect_language_command("J'ai vendu 5 000 cash en anglais") is None
    assert detect_language_command("Réponds-moi en anglais et note 5 000") is None


def test_english_switch_is_persisted_and_writes_nothing(client, db_session):
    number = "+22875500001"
    _sim(client, number, "Bonjour")

    response = _sim(client, number, "Switch to English.")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "English preference saved" in body
    assert client.get("/api/transactions").json() == []

    user = _user_for_number(db_session, number)
    assert user is not None
    assert user.preferred_locale == "en"


def test_english_help_uses_english_scaffold(client, db_session):
    number = "+22875500002"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Switch to English.")

    response = _sim(client, number, "help")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "Here is what I can do" in body
    assert "remain in French" in body


def test_mina_preference_is_stored_without_false_claim(client, db_session):
    number = "+22875500003"
    _sim(client, number, "Bonjour")

    response = _sim(client, number, "Réponds-moi en Mina.")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "Mina" in body
    assert "pas encore prise en charge" in body
    assert "Aucune opération" in body
    assert client.get("/api/transactions").json() == []

    user = _user_for_number(db_session, number)
    assert user is not None
    assert user.preferred_locale == "mina"


def test_ewe_preference_is_stored_without_false_claim(client, db_session):
    number = "+22875500003b"
    _sim(client, number, "Bonjour")

    response = _sim(client, number, "Réponds-moi en Éwé.")
    assert response.status_code == 200
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "Éwé" in body
    assert "pas encore prise en charge" in body
    assert "Aucune opération" in body
    assert client.get("/api/transactions").json() == []

    user = _user_for_number(db_session, number)
    assert user is not None
    assert user.preferred_locale == "ewe"


def test_english_yes_and_no_control_a_pending_without_ambiguity(client):
    number = "+22875500006"
    _sim(client, number, "Bonjour")

    preview = _sim(client, number, "J'ai vendu 4 000 cash")
    assert preview.json()["state"] == "awaiting_transaction_confirmation"
    cancelled = _sim(client, number, "no")
    assert cancelled.json()["state"] == "idle"
    assert client.get("/api/transactions").json() == []

    preview = _sim(client, number, "J'ai vendu 4 000 cash")
    assert preview.json()["state"] == "awaiting_transaction_confirmation"
    confirmed = _sim(client, number, "yes")
    assert confirmed.json()["state"] == "idle"
    assert len(client.get("/api/transactions").json()) == 1


def test_english_read_only_consultation_uses_backend_totals(client):
    number = "+22875500007"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 9 000 cash")
    _sim(client, number, "yes")
    _sim(client, number, "Switch to English.")

    response = _sim(client, number, "How much did I sell today?")
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "Sales recorded today" in body
    assert "9 000 FCFA" in body
    assert "Revenue includes credit sales" in body

    expenses = _sim(client, number, "How much did I spend today?")
    expenses_body = expenses.json()["outbound_messages"][0]["body_text"]
    assert "Professional outflows recorded today" in expenses_body
    assert "Operating expenses" in expenses_body

    balance = _sim(client, number, "What is my balance?")
    balance_body = balance.json()["outbound_messages"][0]["body_text"]
    assert "Here are your theoretical balances" in balance_body
    assert "9 000 FCFA" in balance_body
    assert "theoretical balances" in balance_body


def test_language_change_does_not_cancel_a_pending_confirmation(client):
    number = "+22875500004"
    _sim(client, number, "Bonjour")
    preview = _sim(client, number, "J'ai vendu 9 000 cash")
    assert preview.json()["state"] == "awaiting_transaction_confirmation"

    switched = _sim(client, number, "Parle-moi en français.")
    assert switched.status_code == 200
    assert switched.json()["state"] == "awaiting_transaction_confirmation"
    assert len(client.get("/api/pending-confirmations?status=pending").json()) == 1
    assert client.get("/api/transactions").json() == []


def test_preferences_api_updates_locale_and_display_name(client):
    response = client.patch(
        "/api/auth/me/preferences",
        json={"preferred_locale": "en", "display_name": "Awa"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["preferred_locale"] == "en"
    assert response.json()["language_status"] == "foundation"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["display_name"] == "Awa"
    assert me.json()["user"]["preferred_locale"] == "en"

    for locale in ("ewe", "mina"):
        response = client.patch(
            "/api/auth/me/preferences", json={"preferred_locale": locale}
        )
        assert response.status_code == 200, response.text
        assert response.json()["user"]["preferred_locale"] == locale
        assert response.json()["language_status"] == "not_validated"

    invalid = client.patch(
        "/api/auth/me/preferences", json={"preferred_locale": "de"}
    )
    assert invalid.status_code == 400


def test_proxy_exemption_covers_the_official_meta_paths():
    assert _is_proxy_exempt_path("/webhooks/whatsapp", "GET")
    assert _is_proxy_exempt_path("/webhooks/whatsapp", "POST")
    assert _is_proxy_exempt_path("/webhooks/whatsapp/", "POST")
    assert _is_proxy_exempt_path("/api/webhooks/whatsapp", "GET")
    assert _is_proxy_exempt_path("/api/webhooks/whatsapp/", "POST")
    # Alias singulier : même route, mêmes exemptions, jamais un préfixe large.
    assert _is_proxy_exempt_path("/webhook/whatsapp", "GET")
    assert _is_proxy_exempt_path("/webhook/whatsapp/", "POST")
    assert _is_proxy_exempt_path("/api/webhook/whatsapp", "GET")
    assert not _is_proxy_exempt_path("/webhook/whatsapp-admin", "POST")
    # L'ancien alias n'est plus exposé par le routeur et ne doit pas être exempté.
    assert not _is_proxy_exempt_path("/api/whatsapp/webhook", "POST")
    assert not _is_proxy_exempt_path("/api/whatsapp/webhook-admin", "POST")
    assert _is_proxy_exempt_path("/health/ready", "GET")
    assert not _is_proxy_exempt_path("/api/transactions", "GET")
    assert not _is_proxy_exempt_path("/api/webhooks/whatsapp-admin", "POST")
