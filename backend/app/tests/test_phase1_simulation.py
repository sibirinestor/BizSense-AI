from app.services.message_processor import FALLBACK_MESSAGE, UNSUPPORTED_AUDIO_MESSAGE, WELCOME_MESSAGE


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
    assert data["outbound_messages"][0]["body_text"] == WELCOME_MESSAGE


def test_welcome_not_repeated_on_second_message(client):
    first = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22890000002", "text": "Salut"},
    )
    assert first.status_code == 200
    assert first.json()["outbound_messages"][0]["body_text"] == WELCOME_MESSAGE

    second = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22890000002", "text": "J'ai vendu 25 000 aujourd'hui"},
    )
    assert second.status_code == 200
    second_data = second.json()
    assert len(second_data["outbound_messages"]) == 1
    # Phase 2: this message is a financial operation missing payment method, so BizSense asks for clarification.
    assert "cash ou en mobile money" in second_data["outbound_messages"][0]["body_text"].lower()
    assert WELCOME_MESSAGE not in [m["body_text"] for m in second_data["outbound_messages"]]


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
