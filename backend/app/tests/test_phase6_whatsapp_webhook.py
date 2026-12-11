from __future__ import annotations

import hashlib
import hmac
import json
from types import SimpleNamespace

import pytest

from app.api.deps import get_sale_extraction_provider, get_transcription_provider
from app.api.routes import whatsapp_webhook
from app.main import app
from app.models.conversation import Message
from app.models.finance import Transaction
from app.services.conversation_service import get_or_create_merchant
from app.transcription.simulated import SimulatedTranscriptionProvider


def _seed_registered_account(db_session, wa: str, phone_number_id: str = "123456"):
    """Un numéro rattaché à un compte existant : le webhook traite le message.

    Depuis l'inscription WhatsApp-first, un numéro inconnu entre dans
    l'onboarding et n'écrit aucune conversation métier : ces tests portent sur
    le traitement d'un commerçant déjà inscrit.
    """
    user, business, _identity = get_or_create_merchant(
        db_session,
        wa_id=wa,
        display_phone_number=wa,
        sender_name="Awa",
        phone_number_id=phone_number_id,
    )
    db_session.commit()
    return user, business


def _sign(raw: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def _payload(message: dict, *, phone_number_id="123456", name="Awa") -> bytes:
    body = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "22890000000",
                                "phone_number_id": phone_number_id,
                            },
                            "contacts": [
                                {"profile": {"name": name}, "wa_id": "22890001111"}
                            ],
                            "messages": [message],
                        },
                    }
                ],
            }
        ],
    }
    return json.dumps(body).encode()


class FakeCloudProvider:
    channel = "whatsapp"

    def __init__(self):
        self.sent: list[tuple[str, str]] = []
        self.media_calls: list[str] = []
        self.uploaded: list[tuple[str, str, int]] = []
        self.audio_sent: list[tuple[str, object, bool]] = []

    async def send_text(self, to: str, body: str, metadata=None):
        self.sent.append((to, body))
        return {"external_message_id": f"wamid.out.{len(self.sent)}"}

    async def mark_read(self, message_id: str):
        return None

    async def download_media(self, media_id: str, *, max_bytes: int):
        self.media_calls.append(media_id)
        return b"fake-audio-bytes", "audio/ogg"

    async def upload_media(self, *, filename: str, content: bytes, mime_type: str, max_bytes=None):
        self.uploaded.append((filename, mime_type, len(content)))
        return "media-out-1"

    async def send_audio(self, to: str, *, media_id=None, link=None, voice=False, metadata=None):
        self.audio_sent.append((to, media_id, voice))
        return {"external_message_id": "wamid.audio.out"}


@pytest.fixture
def cloud(monkeypatch):
    settings = SimpleNamespace(
        whatsapp_provider="cloud",
        whatsapp_app_secret="test-app-secret-0123456789",
        whatsapp_verify_token="verify-token",
        whatsapp_access_token="test-token",
        whatsapp_phone_number_id="123456",
        whatsapp_api_version="v21.0",
        whatsapp_graph_base_url="https://graph.facebook.com",
        whatsapp_timeout_seconds=5.0,
        transcription_max_bytes=1024 * 1024,
    )
    monkeypatch.setattr(whatsapp_webhook, "get_settings", lambda: settings)
    provider = FakeCloudProvider()
    monkeypatch.setattr(whatsapp_webhook, "_build_provider", lambda _s: provider)
    transcriber = SimulatedTranscriptionProvider(text="J'ai vendu 5000 cash")
    app.dependency_overrides[get_transcription_provider] = lambda: transcriber
    app.dependency_overrides[get_sale_extraction_provider] = lambda: None
    yield settings, provider, transcriber
    app.dependency_overrides.pop(get_transcription_provider, None)
    app.dependency_overrides.pop(get_sale_extraction_provider, None)


def _post(client, raw: bytes, settings):
    return client.post(
        "/webhooks/whatsapp",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign(raw, settings.whatsapp_app_secret),
        },
    )


def test_webhook_verification_returns_challenge(client, cloud):
    settings, _, _ = cloud
    response = client.get(
        "/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": settings.whatsapp_verify_token,
            "hub.challenge": "987654",
        },
    )
    assert response.status_code == 200
    assert response.text == "987654"

    denied = client.get(
        "/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong",
            "hub.challenge": "1",
        },
    )
    assert denied.status_code == 403


def test_webhook_rejects_bad_signature_and_processes_text(client, cloud, db_session):
    settings, provider, _ = cloud
    _seed_registered_account(db_session, "22890001111")
    raw = _payload(
        {
            "id": "wamid.in.1",
            "from": "22890001111",
            "timestamp": "1700000000",
            "type": "text",
            "text": {"body": "Bonjour"},
        }
    )
    bad = client.post(
        "/webhooks/whatsapp",
        content=raw,
        headers={"X-Hub-Signature-256": "sha256=deadbeef"},
    )
    assert bad.status_code == 403

    response = _post(client, raw, settings)
    assert response.status_code == 200, response.text
    assert response.json()["handled"] == 1
    assert provider.sent and "Bienvenue" in provider.sent[0][1]
    assert db_session.query(Message).filter_by(external_message_id="wamid.in.1").count() == 1


def test_duplicate_meta_event_does_not_send_twice(client, cloud, db_session):
    settings, provider, _ = cloud
    _seed_registered_account(db_session, "22890002222")
    raw = _payload(
        {
            "id": "wamid.in.dup",
            "from": "22890002222",
            "timestamp": "1700000001",
            "type": "text",
            "text": {"body": "Bonjour"},
        }
    )
    first = _post(client, raw, settings)
    assert first.status_code == 200
    sent_after_first = len(provider.sent)

    second = _post(client, raw, settings)
    assert second.status_code == 200
    assert second.json()["handled"] == 1
    assert len(provider.sent) == sent_after_first


def test_webhook_audio_accepts_meta_codec_mime_parameter(client, cloud, db_session):
    settings, provider, _ = cloud
    wa = "22890005555"
    _seed_registered_account(db_session, wa)
    audio = _payload(
        {
            "id": "wamid.audio.codec",
            "from": wa,
            "timestamp": "1700000010",
            "type": "audio",
            "audio": {"id": "media-codec", "mime_type": "audio/ogg; codecs=opus"},
        }
    )
    response = _post(client, audio, settings)
    assert response.status_code == 200, response.text
    assert provider.media_calls == ["media-codec"]
    assert any("confirmer" in body.lower() for _, body in provider.sent)
    assert client.get("/api/transactions").json() == []


def test_webhook_ignores_another_phone_number_id(client, cloud, db_session):
    settings, provider, _ = cloud
    raw = _payload(
        {
            "id": "wamid.other-number",
            "from": "22890006666",
            "timestamp": "1700000011",
            "type": "text",
            "text": {"body": "Bonjour"},
        },
        phone_number_id="999999",
    )
    response = _post(client, raw, settings)
    assert response.status_code == 200
    assert response.json()["handled"] == 0
    assert provider.sent == []
    assert db_session.query(Message).filter_by(external_message_id="wamid.other-number").count() == 0


def test_webhook_audio_is_downloaded_transcribed_and_confirmed(client, cloud, db_session):
    settings, provider, _ = cloud
    wa = "22890003333"
    _seed_registered_account(db_session, wa)
    first = _payload(
        {
            "id": "wamid.text.1",
            "from": wa,
            "timestamp": "1700000002",
            "type": "text",
            "text": {"body": "Bonjour"},
        }
    )
    assert _post(client, first, settings).status_code == 200

    audio = _payload(
        {
            "id": "wamid.audio.1",
            "from": wa,
            "timestamp": "1700000003",
            "type": "audio",
            "audio": {"id": "media-123", "mime_type": "audio/ogg"},
        }
    )
    response = _post(client, audio, settings)
    assert response.status_code == 200, response.text
    assert provider.media_calls == ["media-123"]
    assert any("confirmer" in body.lower() for _, body in provider.sent)
    assert client.get("/api/transactions").json() == []

    confirm = _payload(
        {
            "id": "wamid.text.2",
            "from": wa,
            "timestamp": "1700000004",
            "type": "text",
            "text": {"body": "1"},
        }
    )
    assert _post(client, confirm, settings).status_code == 200
    transactions = db_session.query(Transaction).all()
    assert len(transactions) == 1
    assert transactions[0].amount == 5000


def test_whatsapp_status_is_authenticated_and_never_leaks_secrets(client):
    response = client.get("/api/whatsapp/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] in {"simulated", "cloud", "meta"}
    assert body["transcription_provider"] in {"none", "simulated", "openai"}
    assert "token" not in json.dumps(body).lower()
    assert "secret" not in json.dumps(body).lower()
    assert client.get("/api/whatsapp/status", headers={"X-No-Auth": "1"}).status_code == 401


def test_unsupported_message_type_gets_clear_reply(client, cloud):
    settings, provider, _ = cloud
    raw = _payload(
        {
            "id": "wamid.video.1",
            "from": "22890004444",
            "timestamp": "1700000005",
            "type": "video",
            "video": {"id": "vid-1"},
        }
    )
    response = _post(client, raw, settings)
    assert response.status_code == 200
    assert provider.sent
    assert "photos et les PDF" in provider.sent[0][1]


def _make_text_pdf(text: str) -> bytes:
    objs: list[tuple[int, bytes]] = []

    def obj(n: int, body: bytes) -> None:
        objs.append((n, body))

    content = f"BT /F1 24 Tf 50 750 Td ({text}) Tj ET".encode()
    obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    obj(2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    obj(
        3,
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
    )
    obj(4, b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content))
    obj(5, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = b"%PDF-1.4\n"
    offsets: dict[int, int] = {}
    for n, body in objs:
        offsets[n] = len(out)
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n"
    for n in range(1, 6):
        out += f"{offsets[n]:010d} 00000 n \n".encode()
    out += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF"
    return out


def test_normalize_document_message_captures_media_and_caption():
    from app.integrations.whatsapp_events import WhatsAppMessageKind, normalize_message

    normalized = normalize_message(
        {
            "id": "wamid.doc.1",
            "from": "22890007777",
            "timestamp": "1700000020",
            "type": "document",
            "document": {
                "id": "media-doc-1",
                "mime_type": "application/pdf",
                "filename": "facture.pdf",
                "caption": "facture fournisseur",
            },
        },
        phone_number_id="123456",
    )
    assert normalized is not None
    assert normalized.message_type is WhatsAppMessageKind.DOCUMENT
    assert normalized.media_id == "media-doc-1"
    assert normalized.media_mime_type == "application/pdf"
    assert normalized.media_caption == "facture fournisseur"


def test_webhook_document_pdf_is_extracted_and_proposed(client, cloud, db_session, monkeypatch):
    settings, provider, _ = cloud
    wa = "22890007778"
    _seed_registered_account(db_session, wa)
    pdf_bytes = _make_text_pdf("achete 10 sacs de riz a 4000, total 40000 paye cash")

    async def fake_download(media_id: str, *, max_bytes: int):
        provider.media_calls.append(media_id)
        return pdf_bytes, "application/pdf"

    monkeypatch.setattr(provider, "download_media", fake_download)
    raw = _payload(
        {
            "id": "wamid.doc.facture",
            "from": wa,
            "timestamp": "1700000021",
            "type": "document",
            "document": {
                "id": "media-doc-facture",
                "mime_type": "application/pdf",
                "filename": "facture.pdf",
                "caption": "facture",
            },
        }
    )
    response = _post(client, raw, settings)
    assert response.status_code == 200, response.text
    assert provider.media_calls == ["media-doc-facture"]
    joined = "\n".join(body for _, body in provider.sent)
    assert "40 000" in joined
    assert client.get("/api/transactions").json() == []


def test_webhook_voice_reply_sent_after_audio_when_tts_configured(client, cloud, db_session, monkeypatch):
    import app.api.routes.whatsapp_webhook as webhook

    settings, provider, _ = cloud
    wa = "22890008888"
    _seed_registered_account(db_session, wa)
    first = _payload(
        {
            "id": "wamid.voice.first",
            "from": wa,
            "timestamp": "1700000030",
            "type": "text",
            "text": {"body": "Bonjour"},
        }
    )
    assert _post(client, first, settings).status_code == 200

    class _FakeSpeech:
        async def synthesize(self, text: str) -> bytes:
            return b"fake-opus-reply"

    monkeypatch.setattr(webhook, "build_speech_provider", lambda _settings: _FakeSpeech())

    audio = _payload(
        {
            "id": "wamid.voice.audio",
            "from": wa,
            "timestamp": "1700000031",
            "type": "audio",
            "audio": {"id": "media-voice", "mime_type": "audio/ogg"},
        }
    )
    response = _post(client, audio, settings)
    assert response.status_code == 200, response.text
    # La réponse texte reste envoyée (vérité), le vocal la complète.
    assert any("confirmer" in body.lower() for _, body in provider.sent)
    assert provider.uploaded and provider.uploaded[0][1] == "audio/ogg"
    assert provider.audio_sent == [(wa, "media-out-1", True)]


def test_webhook_no_voice_reply_when_tts_disabled(client, cloud, db_session):
    settings, provider, _ = cloud
    wa = "22890008889"
    _seed_registered_account(db_session, wa)
    audio = _payload(
        {
            "id": "wamid.voice.disabled",
            "from": wa,
            "timestamp": "1700000032",
            "type": "audio",
            "audio": {"id": "media-voice-off", "mime_type": "audio/ogg"},
        }
    )
    assert _post(client, audio, settings).status_code == 200
    assert provider.uploaded == []
    assert provider.audio_sent == []
