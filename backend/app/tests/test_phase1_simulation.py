import json

import httpx
from sqlalchemy import select

from app.api.deps import get_messaging_provider
from app.integrations.whatsapp_cloud import WhatsAppCloudProvider
from app.messaging.simulated import SimulatedWhatsAppProvider
from app.main import app
from app.models.conversation import Conversation
from app.services.confirmation_service import get_active_pending_confirmation
from app.services.message_processor import (
    CANCEL_NO_PENDING_MESSAGE,
    FALLBACK_MESSAGE,
    GREETING_MESSAGE,
    HELP_MESSAGE,
    MENU_CHOICE_GUIDES,
    MENU_INTRO,
    MENU_MESSAGE,
    MENU_QUERIES_MESSAGE,
    NO_MESSAGE,
    THANKS_MESSAGE,
    UNSUPPORTED_AUDIO_MESSAGE,
    WELCOME_MESSAGE,
    WELL_MESSAGE,
    YES_MESSAGE,
    welcome_message_for,
)


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_first_contact_sends_welcome(client):
    resp = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22890000001", "text": "Bonjour"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["state"] == "idle"
    assert data["inbound_message"]["body_text"] == "Bonjour"
    assert len(data["outbound_messages"]) == 1
    assert data["outbound_messages"][0]["body_text"] == welcome_message_for("Merchant")


def test_welcome_not_repeated_on_second_message(client):
    first = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22890000002", "text": "Salut"},
    )
    assert first.status_code == 200
    assert first.json()["outbound_messages"][0]["body_text"] == welcome_message_for("Merchant")

    second = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22890000002", "text": "J'ai vendu 25 000 aujourd'hui"},
    )
    assert second.status_code == 200
    second_data = second.json()
    assert len(second_data["outbound_messages"]) == 1
    # Phase 2: this message is a financial operation missing payment method, so BizSense asks for clarification.
    assert "cash ou en mobile money" in second_data["outbound_messages"][0]["body_text"].lower()
    assert welcome_message_for("Merchant") not in [m["body_text"] for m in second_data["outbound_messages"]]


def test_conversation_persistence_and_history(client):
    number = "+22890000003"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Deuxième message"})

    conversations = client.get("/api/conversations")
    assert conversations.status_code == 200
    convs = conversations.json()
    assert len(convs) == 1
    assert convs[0]["channel_user_id"] == number

    detail = client.get(f"/api/conversations/{convs[0]['id']}")
    assert detail.status_code == 200
    messages = detail.json()["messages"]
    # 1 inbound + 1 welcome outbound + 1 inbound + 1 fallback outbound
    assert len(messages) == 4
    directions = [m["direction"] for m in messages]
    assert directions == ["inbound", "outbound", "inbound", "outbound"]


def test_duplicate_external_message_is_ignored(client):
    payload = {
        "from_number": "+22890000004",
        "text": "Bonjour",
        "external_message_id": "wamid-dup-1",
    }
    first = client.post("/api/simulate/whatsapp", json=payload)
    second = client.post("/api/simulate/whatsapp", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert len(first.json()["outbound_messages"]) == 1
    assert second.json()["outbound_messages"] == []

    conv_id = first.json()["conversation"]["id"]
    detail = client.get(f"/api/conversations/{conv_id}")
    assert detail.status_code == 200
    # Only the original inbound + welcome outbound should be stored.
    assert len(detail.json()["messages"]) == 2


def _send(client, number, text):
    resp = client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_help_menu_after_welcome(client):
    number = "+22890000010"
    assert _send(client, number, "Bonjour")["outbound_messages"][0]["body_text"] == welcome_message_for("Merchant")

    for trigger in ("aide", "AIDE", "que peux-tu faire ?", "qui es-tu ?"):
        data = _send(client, number, trigger)
        assert data["state"] == "idle"
        assert data["outbound_messages"][0]["body_text"] == HELP_MESSAGE
        assert "je n'ai pas compris" not in data["outbound_messages"][0]["body_text"].lower()


def test_greeting_and_thanks_are_answered(client):
    number = "+22890000011"
    _send(client, number, "Bonjour")

    greeting = _send(client, number, "Salut")
    assert greeting["outbound_messages"][0]["body_text"] == GREETING_MESSAGE

    thanks = _send(client, number, "merci beaucoup")
    assert thanks["outbound_messages"][0]["body_text"] == THANKS_MESSAGE


def test_short_answers_are_natural_and_write_nothing(client):
    """« Oui », « ça va bien », « non » seuls : réponse naturelle, aucune écriture."""
    number = "+22890000034"
    _send(client, number, "Bonjour")

    social = _send(client, number, "Comment vas-tu ?")
    assert "Ça va bien" in social["outbound_messages"][0]["body_text"]

    yes = _send(client, number, "Oui")
    assert yes["state"] == "idle"
    assert yes["outbound_messages"][0]["body_text"] == YES_MESSAGE
    assert "pas bien compris" not in yes["outbound_messages"][0]["body_text"].lower()

    well = _send(client, number, "ça va bien")
    assert well["outbound_messages"][0]["body_text"] == WELL_MESSAGE

    agreed = _send(client, number, "d'accord")
    assert agreed["outbound_messages"][0]["body_text"] == YES_MESSAGE

    no = _send(client, number, "Non")
    assert no["state"] == "idle"
    assert no["outbound_messages"][0]["body_text"] == NO_MESSAGE

    # Aucun de ces échanges conversationnels ne crée d'opération.
    assert client.get("/api/transactions").json() == []


def test_menu_and_help_typos_open_their_screens(client):
    """Faute de frappe sur la commande entière (« meu ») = la commande elle-même."""
    number = "+22890000035"
    _send(client, number, "Bonjour")

    for typo in ("meu", "mneu", "men", "menus", "menu ", "Menu"):
        data = _send(client, number, typo)
        assert data["state"] == "idle"
        assert data["outbound_messages"][0]["body_text"] == MENU_MESSAGE, typo

    for typo in ("aid", "aides", "aidee"):
        data = _send(client, number, typo)
        assert data["outbound_messages"][0]["body_text"] == HELP_MESSAGE, typo

    assert client.get("/api/transactions").json() == []


def test_greeting_typo_is_not_help(client):
    """« Helo » (salutation) ne doit pas déclencher l'aide, malgré la proximité avec « help »."""
    number = "+22890000037"
    _send(client, number, "Bonjour")

    for typo in ("Helo", "hallo", "bonjou"):
        data = _send(client, number, typo)
        assert data["state"] == "idle"
        assert data["outbound_messages"][0]["body_text"] == GREETING_MESSAGE, typo

    assert client.get("/api/transactions").json() == []


def test_yes_with_punctuation_still_confirms_pending_preview(client):
    """« Oui ! » face à un aperçu = confirmation explicite, comme « oui »."""
    number = "+22890000036"
    _send(client, number, "Bonjour")
    preview = _send(client, number, "J'ai vendu 5000 cash")
    assert preview["state"] == "awaiting_transaction_confirmation"

    confirmed = _send(client, number, "Oui !")
    assert confirmed["state"] == "idle"
    assert "C'est enregistré" in confirmed["outbound_messages"][0]["body_text"]
    assert len(client.get("/api/transactions").json()) == 1


def test_language_and_reminders_submenus_and_buttons(client):
    """Sous-menus Langue (9) et Rappels (10) : listes, boutons, aucun écrire financier."""
    number = "+22890000038"
    _send(client, number, "Bonjour")

    # Mot seul et numéro de menu ouvrent les mêmes sous-menus.
    by_word = _send(client, number, "langue")
    lang_body = by_word["outbound_messages"][0]["body_text"]
    assert "Quelle langue" in lang_body
    assert "Français" in lang_body and "English" in lang_body
    assert "Mina" in lang_body and "Éwé" in lang_body

    by_number = _send(client, number, "9")
    assert by_number["outbound_messages"][0]["body_text"] == lang_body

    reminders = _send(client, number, "rappels")
    reminders_body = reminders["outbound_messages"][0]["body_text"]
    assert "Rappels et notifications" in reminders_body
    assert "notifications on" in reminders_body

    by_ten = _send(client, number, "10")
    assert by_ten["outbound_messages"][0]["body_text"] == reminders_body

    # Boutons de langue : même persistance que la commande textuelle.
    english = _send(client, number, "lang:en")
    assert "English preference saved" in english["outbound_messages"][0]["body_text"]
    french = _send(client, number, "lang:fr")
    assert "français" in french["outbound_messages"][0]["body_text"]

    # Nom de langue tapé seul (sans appui sur la liste) = même sélection.
    english_by_name = _send(client, number, "English")
    assert "English preference saved" in english_by_name["outbound_messages"][0]["body_text"]
    french_by_name = _send(client, number, "Français")
    french_reply = french_by_name["outbound_messages"][0]["body_text"]
    assert "je te réponds en français" in french_reply
    # Langage simple pour le commerçant : aucun jargon technique.
    assert "backend" not in french_reply.lower()
    assert "moteur" not in french_reply.lower()

    # Boutons de rappels : consentement explicite, puis état, puis désactivation.
    on = _send(client, number, "remind:on")
    assert "Rappels activés" in on["outbound_messages"][0]["body_text"]
    status = _send(client, number, "remind:status")
    assert "ACTIVÉS" in status["outbound_messages"][0]["body_text"]
    receivables = _send(client, number, "remind:receivables")
    assert "Qui te doit encore" in receivables["outbound_messages"][0]["body_text"]
    off = _send(client, number, "remind:off")
    assert "Rappels désactivés" in off["outbound_messages"][0]["body_text"]
    status_off = _send(client, number, "remind:status")
    assert "DÉSACTIVÉS" in status_off["outbound_messages"][0]["body_text"]

    # Retour au menu principal depuis un sous-menu.
    back = _send(client, number, "menu:back")
    assert back["outbound_messages"][0]["body_text"] == MENU_MESSAGE

    # Aucun de ces échanges n'écrit d'opération financière.
    assert client.get("/api/transactions").json() == []


def test_submenu_buttons_do_not_touch_pending_preview(client):
    """Un ancien bouton Langue/Rappels ne doit jamais agir sur l'aperçu courant."""
    number = "+22890000039"
    _send(client, number, "Bonjour")
    preview = _send(client, number, "J'ai vendu 5000 cash")
    assert preview["state"] == "awaiting_transaction_confirmation"

    stale = _send(client, number, "lang:fr")
    assert "menu n'est plus actif" in stale["outbound_messages"][0]["body_text"]
    assert client.get("/api/transactions").json() == []

    stale_reminder = _send(client, number, "remind:on")
    assert "menu n'est plus actif" in stale_reminder["outbound_messages"][0]["body_text"]
    assert client.get("/api/transactions").json() == []

    confirmed = _send(client, number, "1")
    assert confirmed["state"] == "idle"
    assert len(client.get("/api/transactions").json()) == 1


def test_menu_lists_numbered_actions(client):
    number = "+22890000014"
    _send(client, number, "Bonjour")
    data = _send(client, number, "menu")
    body = data["outbound_messages"][0]["body_text"]
    assert body == MENU_MESSAGE
    for expected in ("1. Enregistrer une vente", "5. Voir mes chiffres", "6. Annuler", "7. Aide"):
        assert expected in body


def test_menu_choices_guide_without_writing(client):
    number = "+22890000015"
    _send(client, number, "Bonjour")

    sale = _send(client, number, "1")
    assert sale["state"] == "idle"
    assert sale["outbound_messages"][0]["body_text"] == MENU_CHOICE_GUIDES["1"]

    expense = _send(client, number, "2")
    assert expense["outbound_messages"][0]["body_text"] == MENU_CHOICE_GUIDES["2"]

    queries = _send(client, number, "5")
    # Sous-menu filtrable : le texte de repli contient les exemples + les filtres rapides.
    assert queries["outbound_messages"][0]["body_text"].startswith(MENU_QUERIES_MESSAGE)
    assert "Filtres rapides" in queries["outbound_messages"][0]["body_text"]

    help_reply = _send(client, number, "7")
    assert help_reply["outbound_messages"][0]["body_text"] == HELP_MESSAGE

    # Aucun écrire : le menu ne crée jamais d'opération.
    assert client.get("/api/transactions").json() == []


def test_menu_choice_6_reuses_cancellation_flow(client):
    number = "+22890000016"
    _send(client, number, "Bonjour")
    data = _send(client, number, "6")
    assert "aucune opération confirmée récente" in data["outbound_messages"][0]["body_text"].lower()


def test_pending_confirmation_wins_over_menu_number(client):
    number = "+22890000017"
    _send(client, number, "J'ai vendu 5000 cash")
    confirmed = _send(client, number, "1")
    assert confirmed["state"] == "idle"
    assert "C'est enregistré" in confirmed["outbound_messages"][0]["body_text"]
    assert confirmed["outbound_messages"][0]["body_text"] != MENU_CHOICE_GUIDES["1"]


class _InteractiveSimulator(SimulatedWhatsAppProvider):
    """Simulateur qui accepte l'interactif, sans aucun appel réseau."""

    supports_interactive = True

    async def send_interactive(
        self,
        to: str,
        *,
        body: str,
        buttons: list[dict] | None = None,
        sections: list[dict] | None = None,
        list_button: str | None = None,
        header: str | None = None,
        footer: str | None = None,
        fallback_text: str | None = None,
        metadata: dict | None = None,
    ) -> dict:
        return await self.send_text(
            to,
            body,
            {
                **(metadata or {}),
                "interactive": {
                    "buttons": buttons,
                    "sections": sections,
                    "list_button": list_button,
                    "header": header,
                    "footer": footer,
                },
            },
        )


def _use_interactive_provider():
    provider = _InteractiveSimulator()
    app.dependency_overrides[get_messaging_provider] = lambda: provider
    return provider


def test_menu_is_sent_as_interactive_list_on_interactive_channel(client):
    provider = _use_interactive_provider()
    try:
        number = "+22890000018"
        _send(client, number, "Bonjour")
        data = _send(client, number, "menu")
    finally:
        app.dependency_overrides.pop(get_messaging_provider, None)

    outbound = data["outbound_messages"][0]
    assert outbound["message_type"] == "interactive"
    assert outbound["body_text"] == MENU_INTRO
    payload = provider.sent_messages[-1]["metadata"]["interactive"]
    rows = payload["sections"][0]["rows"]
    assert [row["id"] for row in rows] == [
        "menu:1", "menu:2", "menu:3", "menu:4", "menu:5",
        "menu:6", "menu:7", "menu:8", "menu:9", "menu:10",
    ]
    assert payload["list_button"] == "Voir les options"


def test_preview_is_sent_with_confirmation_buttons(client, db_session):
    provider = _use_interactive_provider()
    try:
        number = "+22890000019"
        _send(client, number, "Bonjour")
        preview = _send(client, number, "J'ai vendu 5000 cash")
        pending = _pending_for(db_session, number)
        confirmed = _send(client, number, "1")
    finally:
        app.dependency_overrides.pop(get_messaging_provider, None)

    outbound = preview["outbound_messages"][0]
    assert outbound["message_type"] == "interactive"
    assert "confirmer" in outbound["body_text"].lower()
    buttons = provider.sent_messages[-2]["metadata"]["interactive"]["buttons"]
    assert [b["id"] for b in buttons] == [
        f"confirm:{pending.id}:confirm",
        f"confirm:{pending.id}:modify",
        f"confirm:{pending.id}:cancel",
    ]
    assert [b["title"] for b in buttons] == ["Confirmer", "Modifier", "Annuler"]
    assert "C'est enregistré" in confirmed["outbound_messages"][0]["body_text"]


def test_stale_menu_row_cannot_confirm_pending(client):
    number = "+22890000021"
    _send(client, number, "Bonjour")
    _send(client, number, "J'ai vendu 5000 cash")

    # Clic sur une ancienne ligne « 1. Enregistrer une vente ».
    stale = _send(client, number, "menu:1")
    assert stale["state"] == "awaiting_transaction_confirmation"
    assert "plus actif" in stale["outbound_messages"][0]["body_text"].lower()
    assert client.get("/api/transactions").json() == []

    # L'aperçu est toujours confirmable normalement ensuite.
    confirmed = _send(client, number, "1")
    assert "C'est enregistré" in confirmed["outbound_messages"][0]["body_text"]
    assert len(client.get("/api/transactions").json()) == 1


def test_stale_menu_row_cannot_cancel_pending(client):
    number = "+22890000022"
    _send(client, number, "Bonjour")
    _send(client, number, "J'ai vendu 5000 cash")

    stale = _send(client, number, "menu:3")
    assert stale["state"] == "awaiting_transaction_confirmation"
    assert "plus actif" in stale["outbound_messages"][0]["body_text"].lower()
    assert client.get("/api/transactions").json() == []

    cancelled = _send(client, number, "3")
    assert cancelled["state"] == "idle"
    assert "annul" in cancelled["outbound_messages"][0]["body_text"].lower()
    assert client.get("/api/transactions").json() == []


def test_menu_prefix_outside_pending_is_still_a_guide(client):
    number = "+22890000023"
    _send(client, number, "Bonjour")
    data = _send(client, number, "menu:1")
    assert data["state"] == "idle"
    assert data["outbound_messages"][0]["body_text"] == MENU_CHOICE_GUIDES["1"]
    assert client.get("/api/transactions").json() == []


def test_confirm_button_confirms_once_and_double_click_writes_nothing_more(client):
    provider = _use_interactive_provider()
    try:
        number = "+22890000024"
        _send(client, number, "Bonjour")
        _send(client, number, "J'ai vendu 5000 cash")
        first = _send(client, number, "confirm")
        second = _send(client, number, "confirm")
    finally:
        app.dependency_overrides.pop(get_messaging_provider, None)

    assert provider.sent_messages  # le flux interactif a bien été exercé
    assert "C'est enregistré" in first["outbound_messages"][0]["body_text"]
    assert second["state"] == "idle"
    assert len(client.get("/api/transactions").json()) == 1


def _pending_for(db_session, number):
    conversation = db_session.execute(
        select(Conversation).where(Conversation.channel_user_id == number)
    ).scalar_one()
    return get_active_pending_confirmation(db_session, conversation.id)


def test_namespaced_confirm_button_is_bound_to_current_pending(client, db_session):
    number = "+22890000031"
    _send(client, number, "Bonjour")
    _send(client, number, "J'ai vendu 5000 cash")
    first_pending = _pending_for(db_session, number)
    assert first_pending is not None

    first = _send(client, number, f"confirm:{first_pending.id}:confirm")
    assert "C'est enregistré" in first["outbound_messages"][0]["body_text"]
    assert len(client.get("/api/transactions").json()) == 1

    _send(client, number, "J'ai vendu 7000 cash")
    second_pending = _pending_for(db_session, number)
    assert second_pending is not None and second_pending.id != first_pending.id

    stale = _send(client, number, f"confirm:{first_pending.id}:confirm")
    assert stale["state"] == "awaiting_transaction_confirmation"
    assert "plus actif" in stale["outbound_messages"][0]["body_text"].lower()
    assert len(client.get("/api/transactions").json()) == 1

    current = _send(client, number, f"confirm:{second_pending.id}:confirm")
    assert "C'est enregistré" in current["outbound_messages"][0]["body_text"]
    assert len(client.get("/api/transactions").json()) == 2


def test_namespaced_modify_and_cancel_buttons_act_on_current_pending(client, db_session):
    number = "+22890000032"
    _send(client, number, "Bonjour")
    _send(client, number, "J'ai vendu 5000 cash")
    pending = _pending_for(db_session, number)

    modified = _send(client, number, f"confirm:{pending.id}:modify")
    assert modified["state"] == "awaiting_transaction_correction"
    assert "modifier" in modified["outbound_messages"][0]["body_text"].lower()
    assert client.get("/api/transactions").json() == []

    cancelled = _send(client, number, f"confirm:{pending.id}:cancel")
    assert cancelled["state"] == "idle"
    assert client.get("/api/transactions").json() == []


def test_legacy_interactive_confirm_id_cannot_act_on_pending(client, db_session):
    number = "+22890000033"
    _send(client, number, "Bonjour")
    _send(client, number, "J'ai vendu 5000 cash")

    legacy = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "confirm", "message_type": "interactive"},
    )
    assert legacy.status_code == 200, legacy.text
    data = legacy.json()
    assert data["state"] == "awaiting_transaction_confirmation"
    assert "plus actif" in data["outbound_messages"][0]["body_text"].lower()
    assert client.get("/api/transactions").json() == []

    typed = _send(client, number, "confirm")
    assert "C'est enregistré" in typed["outbound_messages"][0]["body_text"]
    assert len(client.get("/api/transactions").json()) == 1


def _use_cloud_provider(handler):
    provider = WhatsAppCloudProvider(
        access_token="test-token",
        phone_number_id="123456",
        api_version="v21.0",
        base_url="https://graph.example",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )
    app.dependency_overrides[get_messaging_provider] = lambda: provider
    return provider


def _reject_interactive_accept_text(seen_types: list[str]):
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        seen_types.append(payload["type"])
        if payload["type"] == "interactive":
            return httpx.Response(400, json={"error": {"code": 131047}})
        # Identifiant unique par envoi, comme le fait Meta.
        return httpx.Response(
            200, json={"messages": [{"id": f"wamid.text.{len(seen_types)}"}]}
        )

    return handler


def test_preview_falls_back_to_text_when_interactive_is_rejected(client):
    seen_types: list[str] = []
    _use_cloud_provider(_reject_interactive_accept_text(seen_types))
    try:
        number = "+22890000025"
        _send(client, number, "Bonjour")
        preview = _send(client, number, "J'ai vendu 5000 cash")
        confirmed = _send(client, number, "1")
    finally:
        app.dependency_overrides.pop(get_messaging_provider, None)

    outbound = preview["outbound_messages"][0]
    assert preview["state"] == "awaiting_transaction_confirmation"
    assert outbound["message_type"] == "text"
    assert "confirmer" in outbound["body_text"].lower()
    assert seen_types.count("interactive") == 1
    assert "C'est enregistré" in confirmed["outbound_messages"][0]["body_text"]
    assert len(client.get("/api/transactions").json()) == 1


def test_menu_falls_back_to_full_text_when_interactive_is_rejected(client):
    seen_types: list[str] = []
    _use_cloud_provider(_reject_interactive_accept_text(seen_types))
    try:
        number = "+22890000026"
        _send(client, number, "Bonjour")
        data = _send(client, number, "menu")
    finally:
        app.dependency_overrides.pop(get_messaging_provider, None)

    outbound = data["outbound_messages"][0]
    assert outbound["message_type"] == "text"
    assert outbound["body_text"] == MENU_MESSAGE
    assert seen_types.count("interactive") == 1


def test_text_only_channel_still_gets_text_menu(client):
    number = "+22890000020"
    _send(client, number, "Bonjour")
    data = _send(client, number, "menu")
    outbound = data["outbound_messages"][0]
    assert outbound["message_type"] == "text"
    assert outbound["body_text"] == MENU_MESSAGE


def test_cancel_without_pending_is_explained(client):
    number = "+22890000012"
    _send(client, number, "Bonjour")
    data = _send(client, number, "annuler")
    assert data["state"] == "idle"
    assert data["outbound_messages"][0]["body_text"] == CANCEL_NO_PENDING_MESSAGE


def test_small_talk_does_not_swallow_financial_message(client):
    number = "+22890000013"
    data = _send(client, number, "merci, j'ai vendu 5000 cash")
    assert data["state"] == "awaiting_transaction_confirmation"
    body = data["outbound_messages"][-1]["body_text"]
    assert "Voici l'aperçu" in body
    assert body != THANKS_MESSAGE


def test_audio_message_returns_not_configured_message(client):
    number = "+22890000005"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})
    resp = client.post(
        "/api/simulate/whatsapp",
        json={
            "from_number": number,
            "text": None,
            "message_type": "audio",
            "media_id": "media-123",
            "media_mime_type": "audio/ogg",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["outbound_messages"]) == 1
    assert data["outbound_messages"][0]["body_text"] == UNSUPPORTED_AUDIO_MESSAGE


def test_webhook_placeholder_not_configured(client):
    resp = client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "123"})
    assert resp.status_code == 503
    assert "simulate" in resp.json()["detail"].lower()


def test_invalid_answer_then_confirm_writes_once(client):
    number = "+22890000040"
    _send(client, number, "Bonjour")
    _send(client, number, "J'ai vendu 5000 cash")

    bad = _send(client, number, "n'importe quoi")
    assert "pas compris" in bad["outbound_messages"][0]["body_text"].lower()
    assert client.get("/api/transactions").json() == []

    confirmed = _send(client, number, "1")
    assert "C'est enregistré" in confirmed["outbound_messages"][0]["body_text"]
    assert len(client.get("/api/transactions").json()) == 1

    # Même réponse répétée après enregistrement : aucune écriture supplémentaire.
    _send(client, number, "1")
    assert len(client.get("/api/transactions").json()) == 1


def test_cancellation_confirmation_locks_pending(client, monkeypatch):
    # Lot A : la résolution d'une annulation confirmée doit verrouiller le
    # pending avant d'écrire le reversal et de le marquer CONFIRMED.
    import app.services.message_processor as mp

    number = "+22890000041"
    _send(client, number, "Bonjour")
    _send(client, number, "J'ai vendu 5000 cash")
    _send(client, number, "1")
    assert len(client.get("/api/transactions").json()) == 1

    _send(client, number, "annule la dernière opération")

    calls: list[str] = []
    original = getattr(mp, "lock_instance", None)

    def spy(db, instance):
        calls.append(instance.id)
        if original is not None:
            return original(db, instance)
        return instance

    monkeypatch.setattr(mp, "lock_instance", spy, raising=False)
    _send(client, number, "1")

    assert calls, "pending d'annulation non verrouillé avant résolution"
    # Originale + reversal exactement.
    assert len(client.get("/api/transactions").json()) == 2
