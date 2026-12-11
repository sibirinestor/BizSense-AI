"""Tests de l'intégration Meta WhatsApp (Cloud API).

Aucun test ne contacte Meta : le webhook utilise un provider factice et le
client Graph utilise ``httpx.MockTransport``. Les seuls envois sont des appels
mémoire vers ces doubles.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.api.deps import get_sale_extraction_provider, get_transcription_provider
from app.api.routes import whatsapp_webhook
from app.core.config import Settings
from app.integrations.whatsapp_cloud import (
    WhatsAppCloudError,
    WhatsAppCloudProvider,
    verify_webhook_signature,
)
from app.integrations.whatsapp_events import (
    WhatsAppEventKind,
    WhatsAppMessageKind,
    normalize_message,
    normalize_status,
    normalize_webhook_payload,
)
from app.main import app
from app.models.conversation import Conversation, Message, WebhookEvent
from app.models.enums import (
    MessageDirection,
    MessageStatus,
    MessageType,
)
from app.models.merchant import WhatsAppIdentity
from app.services.conversation_service import (
    get_or_create_conversation,
    get_or_create_merchant,
    persist_outbound_message,
)
from app.services.whatsapp_link_service import unlink_numbers
from app.services.whatsapp_status_handler import apply_status_event
from app.services.whatsapp_window import (
    WhatsAppWindowClosed,
    get_customer_service_window,
    require_freeform_window,
)
from app.transcription.simulated import SimulatedTranscriptionProvider

WA = "22890001111"
PHONE_NUMBER_ID = "123456"


class FakeCloudProvider:
    """Double mémoire : aucun appel réseau, aucun message réel."""

    channel = "whatsapp"
    supports_interactive = True

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.media_calls: list[str] = []
        self.read_calls: list[str] = []

    async def send_text(self, to: str, body: str, metadata=None) -> dict:
        self.sent.append((to, body))
        return {"external_message_id": f"wamid.out.{len(self.sent)}"}

    async def send_interactive(
        self,
        to: str,
        *,
        body: str,
        buttons=None,
        sections=None,
        list_button=None,
        header=None,
        footer=None,
        fallback_text=None,
        metadata=None,
    ) -> dict:
        self.sent.append((to, fallback_text or body))
        return {
            "external_message_id": f"wamid.out.{len(self.sent)}",
            "fallback": "text",
        }

    async def mark_read(self, message_id: str) -> None:
        self.read_calls.append(message_id)

    async def download_media(self, media_id: str, *, max_bytes: int):
        self.media_calls.append(media_id)
        return b"fake-audio-bytes", "audio/ogg"


@pytest.fixture
def cloud(monkeypatch):
    settings = SimpleNamespace(
        whatsapp_provider="cloud",
        whatsapp_app_secret="test-app-secret-0123456789",
        whatsapp_verify_token="verify-token",
        whatsapp_access_token="test-token",
        whatsapp_phone_number_id=PHONE_NUMBER_ID,
        whatsapp_api_version="v21.0",
        whatsapp_graph_base_url="https://graph.facebook.com",
        whatsapp_timeout_seconds=5.0,
        whatsapp_max_attempts=2,
        whatsapp_retry_backoff_seconds=0.0,
        whatsapp_retry_max_backoff_seconds=0.0,
        whatsapp_webhook_rate_limit_per_minute=10_000,
        whatsapp_customer_service_window_hours=24,
        transcription_max_bytes=1024 * 1024,
    )
    monkeypatch.setattr(whatsapp_webhook, "get_settings", lambda: settings)
    provider = FakeCloudProvider()
    monkeypatch.setattr(whatsapp_webhook, "_build_provider", lambda _s: provider)
    transcriber = SimulatedTranscriptionProvider(text="J'ai vendu 5000 cash")
    app.dependency_overrides[get_transcription_provider] = lambda: transcriber
    app.dependency_overrides[get_sale_extraction_provider] = lambda: None
    yield settings, provider
    app.dependency_overrides.pop(get_transcription_provider, None)
    app.dependency_overrides.pop(get_sale_extraction_provider, None)


def _seed_account(db, wa: str = WA, phone_number_id: str = PHONE_NUMBER_ID):
    user, business, _identity = get_or_create_merchant(
        db,
        wa_id=wa,
        display_phone_number=wa,
        sender_name="Awa",
        phone_number_id=phone_number_id,
    )
    db.commit()
    return user, business


def _sign(raw: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def _payload(
    message: dict | None = None,
    *,
    wa_id: str = WA,
    phone_number_id: str = PHONE_NUMBER_ID,
    name: str = "Awa",
    statuses: list[dict] | None = None,
    contacts: bool = True,
    field: str = "messages",
    object_name: str = "whatsapp_business_account",
) -> bytes:
    value: dict = {
        "messaging_product": "whatsapp",
        "metadata": {
            "display_phone_number": "22890000000",
            "phone_number_id": phone_number_id,
        },
    }
    if contacts:
        value["contacts"] = [{"profile": {"name": name}, "wa_id": wa_id}]
    if message is not None:
        value["messages"] = [message]
    if statuses is not None:
        value["statuses"] = statuses
    body = {
        "object": object_name,
        "entry": [
            {
                "id": "waba-1",
                "changes": [{"field": field, "value": value}],
            }
        ],
    }
    return json.dumps(body).encode()


def _post(client, raw: bytes, settings, path: str = "/api/webhooks/whatsapp"):
    return client.post(
        path,
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign(raw, settings.whatsapp_app_secret),
        },
    )


def _text(body: str, message_id: str = "wamid.text.1", wa_id: str = WA) -> dict:
    return {
        "id": message_id,
        "from": wa_id,
        "timestamp": "1700000000",
        "type": "text",
        "text": {"body": body},
    }


# --- Vérification et robustesse du webhook ---------------------------------


def test_api_webhook_verification_accepts_only_valid_challenge(client, cloud):
    settings, _ = cloud
    ok = client.get(
        "/api/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": settings.whatsapp_verify_token,
            "hub.challenge": "challenge-123",
        },
    )
    assert ok.status_code == 200
    assert ok.text == "challenge-123"

    for params in (
        {"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "x"},
        {"hub.mode": "unsubscribe", "hub.verify_token": settings.whatsapp_verify_token, "hub.challenge": "x"},
        {"hub.mode": "subscribe", "hub.challenge": "x"},
    ):
        denied = client.get("/api/webhooks/whatsapp", params=params)
        assert denied.status_code == 403


def test_legacy_webhook_path_remains_available(client, cloud):
    settings, _ = cloud
    ok = client.get(
        "/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": settings.whatsapp_verify_token,
            "hub.challenge": "legacy",
        },
    )
    assert ok.status_code == 200
    assert ok.text == "legacy"


SINGULAR_WEBHOOK_PATHS = ["/webhook/whatsapp", "/api/webhook/whatsapp"]


def test_singular_webhook_alias_verifies_challenge(client, cloud):
    """L'alias singulier (URL souvent saisie dans Meta) répond comme le canonique."""
    settings, _ = cloud
    for path in SINGULAR_WEBHOOK_PATHS:
        ok = client.get(
            path,
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": settings.whatsapp_verify_token,
                "hub.challenge": "challenge-alias",
            },
        )
        assert ok.status_code == 200, ok.text
        assert ok.text == "challenge-alias"
        assert ok.headers["content-type"].startswith("text/plain")

        for params in (
            {"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "x"},
            {
                "hub.mode": "unsubscribe",
                "hub.verify_token": settings.whatsapp_verify_token,
                "hub.challenge": "x",
            },
            {"hub.mode": "subscribe", "hub.challenge": "x"},
        ):
            assert client.get(path, params=params).status_code == 403


def test_singular_webhook_alias_receives_signed_text_once(client, cloud, db_session):
    settings, provider = cloud
    _seed_account(db_session)
    raw = _payload(_text("Bonjour"))

    for path in SINGULAR_WEBHOOK_PATHS:
        bad = client.post(
            path, content=raw, headers={"X-Hub-Signature-256": "sha256=deadbeef"}
        )
        assert bad.status_code == 403
        assert provider.sent == []

    # Le même message livré sur les deux alias reste un seul traitement :
    # l'idempotence ne dépend pas du chemin appelé.
    for path in SINGULAR_WEBHOOK_PATHS:
        response = _post(client, raw, settings, path=path)
        assert response.status_code == 200, response.text
        assert response.json()["handled"] == 1
        assert len(provider.sent) == 1


def test_singular_webhook_alias_accepts_status_events(client, cloud, db_session):
    settings, provider = cloud
    raw = _payload(
        statuses=[
            {
                "id": "wamid.unknown.status",
                "status": "delivered",
                "timestamp": "1700000000",
                "recipient_id": WA,
            }
        ],
        contacts=False,
    )
    for path in SINGULAR_WEBHOOK_PATHS:
        response = _post(client, raw, settings, path=path)
        assert response.status_code == 200, response.text
        assert response.json()["handled"] == 0
        assert provider.sent == []


def test_invalid_signature_is_rejected_without_side_effect(client, cloud, db_session):
    settings, provider = cloud
    raw = _payload(_text("Bonjour"))
    response = client.post(
        "/api/webhooks/whatsapp",
        content=raw,
        headers={"X-Hub-Signature-256": "sha256=deadbeef"},
    )
    assert response.status_code == 403
    assert provider.sent == []
    assert db_session.query(WebhookEvent).count() == 0


def test_signature_verifier_rejects_missing_and_wrong_prefix():
    assert not verify_webhook_signature(b"{}", None, "secret")
    assert not verify_webhook_signature(b"{}", "sha1=abc", "secret")
    assert not verify_webhook_signature(b"{}", "sha256=abc", "")
    assert verify_webhook_signature(b"{}", _sign(b"{}", "secret"), "secret")


def test_malformed_json_is_rejected(client, cloud):
    settings, provider = cloud
    raw = b'{"object": "whatsapp_business_account"'
    response = _post(client, raw, settings)
    assert response.status_code == 400
    assert provider.sent == []


def test_non_object_json_is_rejected(client, cloud):
    settings, _ = cloud
    raw = json.dumps([{"object": "whatsapp_business_account"}]).encode()
    response = _post(client, raw, settings)
    assert response.status_code == 400


def test_event_without_message_is_acknowledged_and_ignored(client, cloud, db_session):
    settings, provider = cloud
    raw = _payload(None, contacts=False)
    response = _post(client, raw, settings)
    assert response.status_code == 200
    assert response.json() == {"status": "received", "handled": 0}
    assert provider.sent == []
    assert db_session.query(WebhookEvent).count() == 0


def test_unknown_object_is_ignored(client, cloud):
    settings, _ = cloud
    raw = _payload(_text("Bonjour"), object_name="page")
    response = _post(client, raw, settings)
    assert response.status_code == 200
    assert response.json() == {"status": "ignored", "handled": 0}


def test_unsupported_webhook_field_is_ignored(client, cloud):
    settings, _ = cloud
    raw = _payload(_text("Bonjour"), field="message_template_status_update")
    response = _post(client, raw, settings)
    assert response.status_code == 200
    assert response.json()["handled"] == 0


# --- Messages entrants ------------------------------------------------------


def test_text_message_is_processed_with_provider_timestamp(client, cloud, db_session):
    settings, provider = cloud
    _seed_account(db_session)
    raw = _payload(_text("Bonjour"))
    response = _post(client, raw, settings)
    assert response.status_code == 200, response.text
    assert response.json()["handled"] == 1
    assert provider.sent

    message = (
        db_session.query(Message)
        .filter_by(external_message_id="wamid.text.1")
        .one()
    )
    assert message.direction is MessageDirection.INBOUND
    payload = json.loads(message.raw_payload)
    assert payload["provider_timestamp"].startswith("2023-11-14")


def test_audio_message_is_downloaded_and_transcribed(client, cloud, db_session):
    settings, provider = cloud
    _seed_account(db_session)
    audio = {
        "id": "wamid.audio.1",
        "from": WA,
        "timestamp": "1700000001",
        "type": "audio",
        "audio": {"id": "media-1", "mime_type": "audio/ogg; codecs=opus"},
    }
    response = _post(client, _payload(audio), settings)
    assert response.status_code == 200, response.text
    assert provider.media_calls == ["media-1"]
    assert any("confirmer" in body.lower() for _, body in provider.sent)


def test_image_is_downloaded_and_extraction_failure_is_explicit(client, cloud, db_session):
    # Parité Baileys/Meta : une image commerciale est téléchargée puis lue
    # (OCR) ; les octets factices du faux provider échouent proprement avec
    # un message clair — jamais une réponse « non pris en charge » ni de
    # texte inventé.
    settings, provider = cloud
    _seed_account(db_session)
    image = {
        "id": "wamid.image.1",
        "from": WA,
        "timestamp": "1700000002",
        "type": "image",
        "image": {"id": "img-1", "mime_type": "image/jpeg"},
    }
    response = _post(client, _payload(image), settings)
    assert response.status_code == 200
    assert provider.media_calls == ["img-1"]
    assert provider.sent
    body = provider.sent[0][1]
    assert "lire" in body.lower() or "ocr" in body.lower()


def test_reaction_is_ignored_without_reply(client, cloud, db_session):
    settings, provider = cloud
    _seed_account(db_session)
    reaction = {
        "id": "wamid.reaction.1",
        "from": WA,
        "timestamp": "1700000003",
        "type": "reaction",
        "reaction": {"emoji": "👍"},
    }
    response = _post(client, _payload(reaction), settings)
    assert response.status_code == 200
    assert provider.sent == []


# --- Idempotence, replay, association --------------------------------------


def test_duplicate_and_replayed_event_send_only_once(client, cloud, db_session):
    settings, provider = cloud
    _seed_account(db_session)
    raw = _payload(_text("Bonjour", "wamid.replay"))
    first = _post(client, raw, settings)
    assert first.status_code == 200
    sent_after_first = len(provider.sent)

    second = _post(client, raw, settings)
    assert second.status_code == 200
    assert second.json()["handled"] == 1
    assert len(provider.sent) == sent_after_first
    assert db_session.query(WebhookEvent).filter_by(idempotency_key="wamid.replay").count() == 1


def test_unassociated_number_does_not_create_business_conversation(client, cloud, db_session):
    settings, provider = cloud
    unknown = "22897770000"
    raw = _payload(_text("Bonjour", "wamid.unknown", wa_id=unknown), wa_id=unknown)
    response = _post(client, raw, settings)
    assert response.status_code == 200
    assert provider.sent  # inscription autonome, pas d'accès métier
    assert (
        db_session.query(Conversation)
        .filter_by(channel_user_id=unknown)
        .count()
        == 0
    )
    assert db_session.query(Message).filter_by(external_message_id="wamid.unknown").count() == 0


def test_revoked_association_does_not_restore_access(client, cloud, db_session):
    settings, provider = cloud
    user, business = _seed_account(db_session)
    assert unlink_numbers(db_session, user=user) == 1
    db_session.commit()

    raw = _payload(_text("Bonjour", "wamid.revoked"))
    response = _post(client, raw, settings)
    assert response.status_code == 200
    assert provider.sent
    assert "déjà rattaché" in provider.sent[-1][1]
    assert (
        db_session.query(Conversation)
        .filter_by(business_id=business.id)
        .count()
        == 0
    )


# --- Statuts et isolation multi-tenant -------------------------------------


def _outbound(db, business, wa: str, external_id: str) -> Message:
    conversation, _ = get_or_create_conversation(
        db, business=business, channel="whatsapp", channel_user_id=wa
    )
    message = persist_outbound_message(
        db,
        conversation=conversation,
        body_text="Réponse",
        message_type=MessageType.TEXT,
        status=MessageStatus.SENT,
        external_message_id=external_id,
    )
    db.commit()
    return message


def test_status_event_advances_outbound_message(client, cloud, db_session):
    settings, _ = cloud
    _user, business = _seed_account(db_session)
    message = _outbound(db_session, business, WA, "wamid.out.status")
    raw = _payload(
        None,
        contacts=False,
        statuses=[
            {
                "id": "wamid.out.status",
                "status": "delivered",
                "timestamp": "1700000010",
                "recipient_id": WA,
            }
        ],
    )
    response = _post(client, raw, settings)
    assert response.status_code == 200
    db_session.expire_all()
    assert message.status is MessageStatus.DELIVERED


def test_status_never_goes_backwards_and_failure_is_terminal(client, cloud, db_session):
    settings, _ = cloud
    _user, business = _seed_account(db_session)
    message = _outbound(db_session, business, WA, "wamid.out.rank")

    for value in ("read", "delivered", "sent"):
        _post(
            client,
            _payload(
                None,
                contacts=False,
                statuses=[{"id": "wamid.out.rank", "status": value}],
            ),
            settings,
        )
    db_session.expire_all()
    assert message.status is MessageStatus.READ

    _post(
        client,
        _payload(
            None,
            contacts=False,
            statuses=[
                {
                    "id": "wamid.out.rank",
                    "status": "failed",
                    "errors": [{"code": 131042}],
                }
            ],
        ),
        settings,
    )
    db_session.expire_all()
    assert message.status is MessageStatus.FAILED
    assert "131042" in (message.error_message or "")


def test_status_cannot_update_another_tenant_message(db_session):
    _user_a, business_a = _seed_account(db_session, "22890000001", "pn-a")
    _user_b, business_b = _seed_account(db_session, "22890000002", "pn-b")
    message_b = _outbound(db_session, business_b, "22890000002", "wamid.tenant.b")

    status = normalize_status(
        {"id": "wamid.tenant.b", "status": "delivered"},
        phone_number_id="pn-a",
    )
    assert status is not None
    result = apply_status_event(db_session, status, phone_number_id="pn-a")
    assert result.applied is False
    db_session.expire_all()
    assert message_b.status is MessageStatus.SENT

    # Le bon tenant peut toujours mettre à jour son message.
    status_b = normalize_status(
        {"id": "wamid.tenant.b", "status": "delivered"},
        phone_number_id="pn-b",
    )
    assert status_b is not None
    assert apply_status_event(db_session, status_b, phone_number_id="pn-b").applied
    db_session.commit()
    db_session.expire_all()
    assert message_b.status is MessageStatus.DELIVERED


def test_status_for_unknown_number_is_ignored(db_session):
    _user, business = _seed_account(db_session)
    message = _outbound(db_session, business, WA, "wamid.unknown.number")
    status = normalize_status(
        {"id": "wamid.unknown.number", "status": "read"},
        phone_number_id="pn-unknown",
    )
    assert status is not None
    assert apply_status_event(db_session, status, phone_number_id="pn-unknown").applied is False
    db_session.expire_all()
    assert message.status is MessageStatus.SENT


# --- Normaliseur ------------------------------------------------------------


def test_normalizer_recognizes_all_required_types():
    message = {
        "id": "wamid.normalize",
        "from": WA,
        "timestamp": "1700000000",
        "type": "text",
        "text": {"body": " Bonjour "},
    }
    normalized = normalize_message(message, phone_number_id=PHONE_NUMBER_ID)
    assert normalized is not None
    assert normalized.message_type is WhatsAppMessageKind.TEXT
    assert normalized.text == "Bonjour"
    assert normalized.contact_id == WA
    assert normalized.recipient_number_id == PHONE_NUMBER_ID
    assert normalized.timestamp == datetime.fromtimestamp(1700000000, tz=timezone.utc)

    audio = normalize_message(
        {"id": "a", "from": WA, "type": "audio", "audio": {"id": "m", "mime_type": "audio/ogg"}},
        phone_number_id=PHONE_NUMBER_ID,
    )
    assert audio is not None and audio.message_type is WhatsAppMessageKind.AUDIO
    assert audio.media_id == "m"

    image = normalize_message(
        {"id": "i", "from": WA, "type": "image", "image": {"id": "img"}},
        phone_number_id=PHONE_NUMBER_ID,
    )
    assert image is not None and image.message_type is WhatsAppMessageKind.IMAGE

    interactive = normalize_message(
        {
            "id": "in",
            "from": WA,
            "type": "interactive",
            "interactive": {"list_reply": {"id": "menu:1", "title": "Vente"}},
        },
        phone_number_id=PHONE_NUMBER_ID,
    )
    assert interactive is not None
    assert interactive.message_type is WhatsAppMessageKind.INTERACTIVE
    assert interactive.interactive_reply_id == "menu:1"
    assert interactive.text == "menu:1"

    unsupported = normalize_message(
        {"id": "u", "from": WA, "type": "sticker"},
        phone_number_id=PHONE_NUMBER_ID,
    )
    assert unsupported is not None
    assert unsupported.message_type is WhatsAppMessageKind.UNSUPPORTED
    assert unsupported.is_silent is False


def test_normalizer_skips_malformed_and_silent_events():
    assert normalize_message({"id": "x"}) is None
    assert normalize_message({"from": WA}) is None

    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": PHONE_NUMBER_ID},
                            "messages": [
                                {"id": "ok", "from": WA, "type": "reaction", "reaction": {}},
                                {"from": WA, "type": "text"},
                            ],
                        },
                    }
                ],
            }
        ],
    }
    batch = normalize_webhook_payload(payload)
    assert len(batch.events) == 1
    assert batch.events[0].message is not None
    assert batch.events[0].message.is_silent is True
    assert batch.invalid == 1


def test_normalizer_rejects_wrong_object_and_bad_entry():
    wrong = normalize_webhook_payload({"object": "page"})
    assert wrong.object_ok is False
    assert wrong.events == []

    bad = normalize_webhook_payload({"object": "whatsapp_business_account", "entry": "nope"})
    assert bad.object_ok is True
    assert bad.invalid == 1
    assert bad.events == []


def test_normalizer_status_keeps_metadata_and_error_code():
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {
                                "phone_number_id": PHONE_NUMBER_ID,
                                "display_phone_number": "22890000000",
                            },
                            "statuses": [
                                {
                                    "id": "wamid.status",
                                    "status": "failed",
                                    "timestamp": "1700000005",
                                    "recipient_id": WA,
                                    "errors": [{"code": 131047, "title": "secret"}],
                                    "pricing": {"billable": True},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    batch = normalize_webhook_payload(payload)
    assert len(batch.events) == 1
    event = batch.events[0]
    assert event.kind is WhatsAppEventKind.STATUS
    assert event.status is not None
    assert event.status.error_code == 131047
    assert event.status.channel.display_phone_number == "22890000000"
    assert event.status.pricing == {"billable": True}


# --- Client Cloud : erreurs, timeouts, retries, audio -----------------------


def _graph_provider(handler, **kwargs) -> WhatsAppCloudProvider:
    return WhatsAppCloudProvider(
        access_token="secret-token",
        phone_number_id=PHONE_NUMBER_ID,
        api_version="v21.0",
        base_url="https://graph.example",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
        sleep=lambda _delay: asyncio.sleep(0),
        **kwargs,
    )


@pytest.mark.asyncio
async def test_send_text_success_with_mock_transport():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"messages": [{"id": "wamid.sent.1"}]})

    result = await _graph_provider(handler).send_text(WA, "Bonjour")
    assert result["external_message_id"] == "wamid.sent.1"
    assert seen["auth"] == "Bearer secret-token"


@pytest.mark.asyncio
async def test_graph_error_is_not_retried_and_body_is_not_leaked():
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(
            400,
            json={"error": {"code": 131047, "message": "secret body"}},
        )

    with pytest.raises(WhatsAppCloudError) as exc:
        await _graph_provider(handler, max_attempts=3).send_text(WA, "Bonjour")
    assert len(calls) == 1
    assert "131047" in str(exc.value)
    assert "secret body" not in str(exc.value)


@pytest.mark.asyncio
async def test_retry_on_429_then_success():
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "0"}, json={"error": {"code": 4}})
        return httpx.Response(200, json={"messages": [{"id": "wamid.retry"}]})

    result = await _graph_provider(handler, max_attempts=2).send_text(WA, "Bonjour")
    assert len(calls) == 2
    assert result["external_message_id"] == "wamid.retry"


@pytest.mark.asyncio
async def test_retry_on_safe_connect_error_then_success():
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json={"messages": [{"id": "wamid.connect"}]})

    result = await _graph_provider(handler, max_attempts=2).send_text(WA, "Bonjour")
    assert len(calls) == 2
    assert result["external_message_id"] == "wamid.connect"


@pytest.mark.asyncio
async def test_read_timeout_is_not_retried_to_avoid_duplicates():
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(WhatsAppCloudError):
        await _graph_provider(handler, max_attempts=3).send_text(WA, "Bonjour")
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_retry_exhaustion_raises():
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503, json={"error": {"code": 2}})

    with pytest.raises(WhatsAppCloudError):
        await _graph_provider(handler, max_attempts=3).send_text(WA, "Bonjour")
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_audio_upload_then_send_without_real_network():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "media-uploaded"})
        payload = json.loads(request.content)
        assert payload["type"] == "audio"
        assert payload["audio"]["id"] == "media-uploaded"
        return httpx.Response(200, json={"messages": [{"id": "wamid.audio.out"}]})

    provider = _graph_provider(handler)
    media_id = await provider.upload_media(
        filename="voice.ogg",
        content=b"OggS-fake",
        mime_type="audio/ogg; codecs=opus",
        max_bytes=1024,
    )
    assert media_id == "media-uploaded"
    result = await provider.send_audio(WA, media_id=media_id)
    assert result["external_message_id"] == "wamid.audio.out"
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_audio_upload_rejects_oversize_and_bad_mime_before_network():
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json={"id": "never"})

    provider = _graph_provider(handler)
    with pytest.raises(WhatsAppCloudError):
        await provider.upload_media(
            filename="voice.ogg", content=b"x" * 20, mime_type="audio/ogg", max_bytes=10
        )
    with pytest.raises(WhatsAppCloudError):
        await provider.upload_media(
            filename="voice.exe", content=b"x", mime_type="application/octet-stream"
        )
    assert calls == []


@pytest.mark.asyncio
async def test_send_audio_requires_exactly_one_source_and_https_link():
    provider = _graph_provider(lambda request: httpx.Response(200, json={}))
    with pytest.raises(ValueError):
        await provider.send_audio(WA)
    with pytest.raises(ValueError):
        await provider.send_audio(WA, media_id="m", link="https://example.test/a.ogg")
    with pytest.raises(ValueError):
        await provider.send_audio(WA, link="http://example.test/a.ogg")


@pytest.mark.asyncio
async def test_send_template_builds_meta_payload():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"messages": [{"id": "wamid.template"}]})

    result = await _graph_provider(handler).send_template(
        WA, name="confirmation_vente", language_code="fr"
    )
    assert result["external_message_id"] == "wamid.template"
    assert seen["type"] == "template"
    assert seen["template"]["name"] == "confirmation_vente"


# --- Fenêtre 24 h et configuration -----------------------------------------


def test_customer_service_window_open_then_closed(db_session):
    _user, business = _seed_account(db_session)
    conversation, _ = get_or_create_conversation(
        db_session, business=business, channel="whatsapp", channel_user_id=WA
    )
    now = datetime.now(timezone.utc)
    db_session.add(
        Message(
            conversation_id=conversation.id,
            business_id=business.id,
            direction=MessageDirection.INBOUND,
            message_type=MessageType.TEXT,
            status=MessageStatus.PROCESSED,
            external_message_id="wamid.window",
            body_text="Bonjour",
            created_at=now,
        )
    )
    db_session.commit()

    window = get_customer_service_window(
        db_session, wa_id=WA, phone_number_id=PHONE_NUMBER_ID
    )
    assert window.is_open is True
    require_freeform_window(db_session, wa_id=WA, phone_number_id=PHONE_NUMBER_ID)

    old = now - timedelta(hours=25)
    db_session.query(Message).filter_by(external_message_id="wamid.window").update(
        {"created_at": old}
    )
    db_session.commit()
    closed = get_customer_service_window(
        db_session, wa_id=WA, phone_number_id=PHONE_NUMBER_ID
    )
    assert closed.is_open is False
    with pytest.raises(WhatsAppWindowClosed):
        require_freeform_window(db_session, wa_id=WA, phone_number_id=PHONE_NUMBER_ID)


def test_meta_aliases_fill_canonical_settings():
    settings = Settings(
        _env_file=None,
        whatsapp_access_token="",
        whatsapp_phone_number_id="",
        whatsapp_business_account_id="",
        whatsapp_app_secret="",
        whatsapp_verify_token="",
        whatsapp_api_version="",
        meta_whatsapp_access_token="meta-token",
        meta_whatsapp_phone_number_id="meta-phone",
        meta_whatsapp_business_account_id="meta-waba",
        meta_whatsapp_app_secret="meta-secret",
        meta_whatsapp_verify_token="meta-verify",
        meta_graph_api_version="v99.0",
    )
    assert settings.whatsapp_access_token == "meta-token"
    assert settings.whatsapp_phone_number_id == "meta-phone"
    assert settings.whatsapp_business_account_id == "meta-waba"
    assert settings.whatsapp_app_secret == "meta-secret"
    assert settings.whatsapp_verify_token == "meta-verify"
    assert settings.whatsapp_api_version == "v99.0"
    assert settings.whatsapp_cloud_configured is True


def test_canonical_settings_win_over_meta_aliases():
    settings = Settings(
        _env_file=None,
        whatsapp_access_token="canonical",
        meta_whatsapp_access_token="alias",
    )
    assert settings.whatsapp_access_token == "canonical"


def test_webhook_rate_limit_returns_429(client, cloud, db_session):
    settings, _ = cloud
    settings.whatsapp_webhook_rate_limit_per_minute = 1
    _seed_account(db_session)
    raw = _payload(_text("Bonjour", "wamid.rate.1"))
    first = _post(client, raw, settings)
    assert first.status_code == 200
    second = _post(client, _payload(_text("Bonjour", "wamid.rate.2")), settings)
    assert second.status_code == 429
