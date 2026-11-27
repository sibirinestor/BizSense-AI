from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.api.routes.whatsapp_webhook import interactive_reply_text
from app.models.enums import MessageType
from app.integrations.whatsapp_cloud import (
    WhatsAppCloudError,
    WhatsAppCloudProvider,
    build_interactive_payload,
    verify_webhook_signature,
)


def _provider(handler) -> WhatsAppCloudProvider:
    return WhatsAppCloudProvider(
        access_token="secret-token",
        phone_number_id="123456",
        api_version="v21.0",
        base_url="https://graph.example",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_send_text_calls_graph_with_bearer_and_returns_message_id():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.content
        return httpx.Response(200, json={"messages": [{"id": "wamid.out.1"}]})

    result = await _provider(handler).send_text("22890000000", "Bonjour")
    assert result["external_message_id"] == "wamid.out.1"
    assert seen["url"] == "https://graph.example/v21.0/123456/messages"
    assert seen["auth"] == "Bearer secret-token"
    assert b"Bonjour" in seen["body"]


@pytest.mark.asyncio
async def test_send_text_error_does_not_leak_body():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad token"})

    with pytest.raises(WhatsAppCloudError) as exc:
        await _provider(handler).send_text("22890000000", "Bonjour")
    assert "401" in str(exc.value)
    assert "bad token" not in str(exc.value)


@pytest.mark.asyncio
async def test_download_media_two_steps_and_streaming_limit():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/media-1"):
            return httpx.Response(
                200,
                json={
                    "url": "https://lookaside.example/audio.ogg",
                    "mime_type": "audio/ogg",
                    "file_size": "4",
                },
            )
        assert request.headers.get("authorization") == "Bearer secret-token"
        return httpx.Response(200, content=b"abcd", headers={"content-type": "audio/ogg"})

    content, mime = await _provider(handler).download_media("media-1", max_bytes=10)
    assert content == b"abcd"
    assert mime == "audio/ogg"


@pytest.mark.asyncio
async def test_download_media_rejects_declared_oversize_without_download():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(
            200,
            json={"url": "https://lookaside.example/big.ogg", "file_size": 999999},
        )

    with pytest.raises(WhatsAppCloudError):
        await _provider(handler).download_media("media-1", max_bytes=10)
    assert len(calls) == 1


def test_download_media_rejects_invalid_metadata_json():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json", headers={"content-type": "application/json"})

    with pytest.raises(WhatsAppCloudError) as exc:
        asyncio.run(_provider(handler).download_media("media-invalid", max_bytes=10))
    assert "not valid JSON" in str(exc.value)


@pytest.mark.asyncio
async def test_send_interactive_list_posts_graph_list_payload():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"messages": [{"id": "wamid.out.2"}]})

    result = await _provider(handler).send_interactive(
        "22890000000",
        body="Que veux-tu faire ?",
        list_button="Voir les options",
        sections=[
            {
                "title": "Actions",
                "rows": [
                    {"id": "1", "title": "Enregistrer une vente", "description": "Ex. 5 000 cash"},
                    {"id": "5", "title": "Consulter mes chiffres"},
                ],
            }
        ],
        footer="Écris aide pour les exemples",
    )
    assert result["external_message_id"] == "wamid.out.2"
    assert seen["body"]["type"] == "interactive"
    interactive = seen["body"]["interactive"]
    assert interactive["type"] == "list"
    assert interactive["action"]["button"] == "Voir les options"
    rows = interactive["action"]["sections"][0]["rows"]
    assert [row["id"] for row in rows] == ["1", "5"]
    assert rows[0]["description"] == "Ex. 5 000 cash"


@pytest.mark.asyncio
async def test_send_interactive_buttons_carry_ids():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"messages": [{"id": "wamid.out.3"}]})

    await _provider(handler).send_interactive(
        "22890000000",
        body="Confirmer la vente ?",
        buttons=[
            {"id": "1", "title": "Confirmer"},
            {"id": "2", "title": "Modifier"},
            {"id": "3", "title": "Annuler"},
        ],
    )
    interactive = seen["body"]["interactive"]
    assert interactive["type"] == "button"
    assert [b["reply"]["id"] for b in interactive["action"]["buttons"]] == ["1", "2", "3"]


@pytest.mark.asyncio
async def test_send_interactive_falls_back_to_text_on_meta_error():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        bodies.append(payload)
        if payload["type"] == "interactive":
            return httpx.Response(400, json={"error": {"code": 131047}})
        return httpx.Response(200, json={"messages": [{"id": "wamid.fallback.1"}]})

    result = await _provider(handler).send_interactive(
        "22890000000",
        body="Que veux-tu faire ?",
        buttons=[{"id": "confirm", "title": "Confirmer"}],
        fallback_text="Texte complet de repli",
    )
    assert result["fallback"] == "text"
    assert result["external_message_id"] == "wamid.fallback.1"
    assert [payload["type"] for payload in bodies] == ["interactive", "text"]
    assert bodies[1]["text"]["body"] == "Texte complet de repli"


@pytest.mark.asyncio
async def test_send_interactive_fallback_failure_raises_without_retry():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(400, json={"error": {"code": 100}})

    with pytest.raises(WhatsAppCloudError) as exc:
        await _provider(handler).send_interactive(
            "22890000000",
            body="Que veux-tu faire ?",
            buttons=[{"id": "confirm", "title": "Confirmer"}],
            fallback_text="Texte complet de repli",
        )
    assert "400" in str(exc.value)
    # Un interactif puis un texte : aucune boucle de retry.
    assert [payload["type"] for payload in bodies] == ["interactive", "text"]


@pytest.mark.asyncio
async def test_webhook_transmits_interactive_selection_as_text(monkeypatch):
    from app.api.routes import whatsapp_webhook

    captured = {}

    async def fake_process(db, **kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(whatsapp_webhook, "process_inbound_message", fake_process)

    class FakeProvider:
        async def mark_read(self, message_id: str) -> None:
            return None

        async def send_text(self, to: str, body: str, metadata=None) -> dict:
            return {"provider": "fake"}

    await whatsapp_webhook._handle_message(
        provider=FakeProvider(),
        message={
            "from": "22890000000",
            "id": "wamid.interactive.1",
            "type": "interactive",
            "interactive": {
                "type": "list_reply",
                "list_reply": {"id": "menu:1", "title": "Enregistrer une vente"},
            },
        },
        sender_name=None,
        phone_number_id="pn-test",
        max_audio_bytes=1024,
        transcription_provider=None,
        sale_extraction_provider=None,
    )

    payload = captured["payload"]
    assert payload.text == "menu:1"
    assert payload.message_type == MessageType.INTERACTIVE
    assert payload.external_message_id == "wamid.interactive.1"


def test_interactive_payload_respects_meta_limits():
    with pytest.raises(ValueError):
        build_interactive_payload(body="x", buttons=[{"id": str(i)} for i in range(4)])
    with pytest.raises(ValueError):
        build_interactive_payload(
            body="x",
            list_button="Voir",
            sections=[{"rows": [{"id": str(i)} for i in range(11)]}],
        )
    long_row = build_interactive_payload(
        body="y" * 2000,
        list_button="Voir les options",
        sections=[{"rows": [{"id": "1", "title": "T" * 40, "description": "D" * 120}]}],
    )
    assert len(long_row["body"]["text"]) == 1024
    row = long_row["action"]["sections"][0]["rows"][0]
    assert len(row["title"]) == 24
    assert len(row["description"]) == 72


def test_interactive_reply_text_reads_button_and_list_ids():
    assert interactive_reply_text(
        {"interactive": {"type": "button_reply", "button_reply": {"id": "1", "title": "Confirmer"}}}
    ) == "1"
    assert interactive_reply_text(
        {"interactive": {"type": "list_reply", "list_reply": {"id": "5", "title": "Chiffres"}}}
    ) == "5"
    # Repli sur le titre si Meta omet l'id.
    assert interactive_reply_text(
        {"interactive": {"type": "button_reply", "button_reply": {"title": "Annuler"}}}
    ) == "Annuler"
    assert interactive_reply_text({"interactive": {"type": "nfm_reply"}}) is None
    assert interactive_reply_text({"type": "text"}) is None


def test_signature_verification_is_strict():
    raw = b'{"object":"whatsapp_business_account"}'
    import hashlib
    import hmac

    signature = "sha256=" + hmac.new(b"secret", raw, hashlib.sha256).hexdigest()
    assert verify_webhook_signature(raw, signature, "secret") is True
    assert verify_webhook_signature(raw + b"x", signature, "secret") is False
    assert verify_webhook_signature(raw, signature, "") is False
    assert verify_webhook_signature(raw, None, "secret") is False
    assert verify_webhook_signature(raw, "sha1=abc", "secret") is False
