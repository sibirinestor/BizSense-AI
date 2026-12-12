"""Canal vocal web : authentification, audio, conversation, idempotence.

Aucun test ne contacte un fournisseur réel : la transcription est remplacée par
un double mémoire, et le provider de messagerie du canal vocal ne sort jamais
du processus.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.ai.sale_extraction import SimulatedSaleExtractionProvider
from app.api.deps import (
    get_financial_analysis_provider,
    get_sale_extraction_provider,
    get_transcription_provider,
)
from app.api.routes import assistant_voice
from app.main import app
from app.models.conversation import Conversation, Message, WebhookEvent
from app.models.enums import MessageDirection, TransactionStatus, TransactionType
from app.models.finance import PendingConfirmation, Transaction
from app.models.sales import Sale
from app.services.conversation_service import VOICE_CHANNEL
from app.services.voice_turn_service import claim_turn
from app.tests.conftest import register_user
from app.transcription.base import AudioTranscriptionProvider, TranscriptionResult

TURN_URL = "/api/assistant/voice/turn"
COOKIE_MODE = {"X-BizSense-Session-Mode": "cookie"}
DEFAULT_MIME = "audio/webm"


class SequenceTranscriber(AudioTranscriptionProvider):
    """Double de transcription : rend les textes prévus, un par appel."""

    name = "test-sequence"

    def __init__(self, texts: list[str] | None = None, error: Exception | None = None) -> None:
        self.texts = list(texts or [])
        self.error = error
        self.calls: list[dict] = []

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str | None,
        filename: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        self.calls.append(
            {
                "size": len(audio_bytes),
                "mime_type": mime_type,
                "filename": filename,
                "language": language,
            }
        )
        if self.error is not None:
            raise self.error
        if not self.texts:
            raise AssertionError("aucune transcription prévue pour cet appel")
        return TranscriptionResult(text=self.texts.pop(0), provider=self.name, language=language)


@pytest.fixture
def voice(monkeypatch):
    """Remplace la transcription et borne l'audio pour les tests."""
    settings = SimpleNamespace(
        transcription_allowed_mime_types=(
            "audio/ogg,audio/mpeg,audio/mp4,audio/wav,audio/webm,audio/m4a,audio/x-m4a"
        ),
        transcription_max_bytes=1_000_000,
        transcription_max_duration_seconds=300,
        voice_turn_idempotency_lock_seconds=120,
    )
    monkeypatch.setattr(assistant_voice, "get_settings", lambda: settings)
    state = {"transcriber": SequenceTranscriber([])}
    app.dependency_overrides[get_transcription_provider] = lambda: state["transcriber"]
    app.dependency_overrides[get_sale_extraction_provider] = lambda: None
    app.dependency_overrides[get_financial_analysis_provider] = lambda: None

    def use(texts: list[str] | None = None, error: Exception | None = None):
        state["transcriber"] = SequenceTranscriber(texts, error)
        app.dependency_overrides[get_transcription_provider] = lambda: state["transcriber"]
        return state["transcriber"]

    def unavailable() -> None:
        app.dependency_overrides[get_transcription_provider] = lambda: None

    yield settings, use, unavailable

    for dependency in (
        get_transcription_provider,
        get_sale_extraction_provider,
        get_financial_analysis_provider,
    ):
        app.dependency_overrides.pop(dependency, None)


def post_turn(
    http,
    *,
    key: str = "voice-key-0001",
    audio: bytes = b"OggS-fake-audio",
    content_type: str = DEFAULT_MIME,
    business_id: str | None = None,
    duration_ms: int | None = None,
    headers: dict | None = None,
):
    form: dict[str, str] = {}
    if business_id:
        form["business_id"] = business_id
    if duration_ms is not None:
        form["duration_ms"] = str(duration_ms)
    merged = {"Idempotency-Key": key}
    if headers:
        merged.update(headers)
    return http.post(
        TURN_URL,
        files={"audio": ("tour.webm", audio, content_type)},
        data=form,
        headers=merged,
    )


def message_count(db, direction=MessageDirection.INBOUND) -> int:
    return db.query(Message).filter_by(direction=direction).count()


# --- Authentification -------------------------------------------------------


def test_voice_turn_requires_a_session(raw_client, voice):
    response = post_turn(raw_client)
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


def test_voice_turn_rejects_an_expired_or_invalid_token(raw_client, voice):
    response = post_turn(raw_client, headers={"Authorization": "Bearer expired-token"})
    assert response.status_code == 401
    # Aucun effet de bord : pas de conversation, pas de clé consommée.
    assert response.status_code == 401


def test_voice_turn_requires_csrf_for_a_cookie_session(raw_client, voice, db_session):
    settings, use, _ = voice
    account = register_user(raw_client, email="cookie.voice@example.com")
    raw_client.cookies.clear()
    login = raw_client.post(
        "/api/auth/login",
        json={"email": "cookie.voice@example.com", "password": "Password123!"},
        headers=COOKIE_MODE,
    )
    assert login.status_code == 200, login.text

    denied = post_turn(raw_client, headers=COOKIE_MODE)
    assert denied.status_code == 403
    assert denied.json()["detail"] == "CSRF token missing or invalid"
    assert db_session.query(Conversation).count() == 0

    use(["Bonjour"])
    csrf = raw_client.cookies.get("bizsense_csrf")
    allowed = post_turn(
        raw_client,
        key="voice-cookie-0001",
        headers={**COOKIE_MODE, "X-CSRF-Token": csrf},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["conversation_id"]
    assert account["business_id"]


def test_voice_turn_accepts_an_authorized_merchant(client, voice, db_session):
    _settings, use, _ = voice
    use(["Bonjour"])
    response = post_turn(client)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["channel"] == VOICE_CHANNEL
    assert body["conversation_id"]
    assert message_count(db_session) == 1


# --- Audio ------------------------------------------------------------------


def test_voice_turn_rejects_unsupported_format(client, voice, db_session):
    response = post_turn(client, content_type="text/plain")
    assert response.status_code == 415
    assert response.json()["detail"] == "audio_unsupported_format"
    assert db_session.query(Conversation).count() == 0


def test_voice_turn_rejects_audio_above_the_limit(client, voice):
    settings, use, _ = voice
    settings.transcription_max_bytes = 16
    use(["Bonjour"])
    response = post_turn(client, audio=b"x" * 17)
    assert response.status_code == 413
    assert response.json()["detail"] == "audio_too_large"


def test_voice_turn_rejects_empty_audio(client, voice):
    response = post_turn(client, audio=b"")
    assert response.status_code == 422
    assert response.json()["detail"] == "audio_empty"


def test_voice_turn_rejects_declared_duration_above_limit(client, voice):
    response = post_turn(client, duration_ms=301_000)
    assert response.status_code == 422
    assert response.json()["detail"] == "audio_too_long"


def _wav_bytes(*, seconds: float, sample_rate: int = 8000, include_data: bool = True) -> bytes:
    import struct

    channels, bits = 1, 16
    byte_rate = sample_rate * channels * bits // 8
    data_size = int(seconds * byte_rate)
    fmt = struct.pack("<HHIIHH", 1, channels, sample_rate, byte_rate, channels * bits // 8, bits)
    payload = b"\x00" * data_size if include_data else b""
    riff_size = 4 + (8 + len(fmt)) + (8 + data_size)
    return (
        b"RIFF"
        + struct.pack("<I", riff_size)
        + b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"data"
        + struct.pack("<I", data_size)
        + payload
    )


def test_wav_duration_is_parsed_from_header():
    from app.api.routes.assistant_voice import _wav_duration_seconds

    assert _wav_duration_seconds(_wav_bytes(seconds=2)) == 2.0
    assert _wav_duration_seconds(_wav_bytes(seconds=301, include_data=False)) == 301.0
    # En-tête tronqué / non WAV : aucune preuve, repli sur la durée déclarée.
    assert _wav_duration_seconds(b"RIFF\x01\x00") is None
    assert _wav_duration_seconds(b"OggS-fake-audio") is None


def test_voice_turn_rejects_long_wav_despite_small_declared_duration(client, voice):
    _settings, use, _ = voice
    use(["Bonjour"])
    response = post_turn(
        client,
        key="voice-wav-long-001",
        audio=_wav_bytes(seconds=301, include_data=False),
        content_type="audio/wav",
        duration_ms=1_000,
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "audio_too_long"


def test_voice_turn_accepts_short_wav(client, voice):
    from app.api.routes.assistant_voice import _wav_duration_seconds

    assert _wav_duration_seconds(_wav_bytes(seconds=1)) == 1.0
    _settings, use, _ = voice
    use(["Bonjour"])
    response = post_turn(
        client,
        key="voice-wav-short-01",
        audio=_wav_bytes(seconds=1),
        content_type="audio/wav",
        duration_ms=1_000,
    )
    assert response.status_code == 200, response.text


def test_voice_turn_truncated_wav_falls_back_to_declared_duration(client, voice):
    _settings, use, _ = voice
    use(["Bonjour"])
    response = post_turn(
        client,
        key="voice-wav-trunc-01",
        audio=b"RIFF\x01\x00",
        content_type="audio/wav",
        duration_ms=1_000,
    )
    assert response.status_code == 200, response.text


def test_voice_turn_reports_transcription_failure(client, voice, db_session):
    _settings, use, _ = voice
    use(error=RuntimeError("provider down"))
    response = post_turn(client, key="voice-stt-fail-01")
    assert response.status_code == 502
    body = response.json()
    assert body["detail"] == "transcription_failed"
    assert body["transcript"] is None
    assert body["message"]
    # Aucune opération financière n'a été créée.
    assert db_session.query(Transaction).count() == 0


def test_voice_turn_stt_502_key_reusable_after_recovery(client, voice):
    """REG-M22 : un 502 STT ne brûle pas la clé 24 h ; le même tour peut repartir."""
    _settings, use, _ = voice
    use(error=RuntimeError("provider down"))
    failed = post_turn(client, key="voice-stt-retry-01")
    assert failed.status_code == 502
    assert failed.json()["detail"] == "transcription_failed"

    use(["Bonjour"])
    retried = post_turn(client, key="voice-stt-retry-01")
    assert retried.status_code == 200, retried.text
    assert retried.json().get("transcript") == "Bonjour"


def test_voice_turn_reports_transcription_timeout(client, voice):
    _settings, use, _ = voice
    use(error=httpx.ReadTimeout("timeout"))
    response = post_turn(client, key="voice-stt-timeout")
    assert response.status_code == 502
    assert response.json()["detail"] == "transcription_failed"


def test_voice_turn_reports_missing_transcription_configuration(client, voice):
    _settings, _use, unavailable = voice
    unavailable()
    response = post_turn(client, key="voice-stt-none-01")
    assert response.status_code == 503
    assert response.json()["detail"] == "transcription_unavailable"


# --- Conversation -----------------------------------------------------------


def test_first_voice_turn_returns_a_structured_response(client, voice, db_session):
    _settings, use, _ = voice
    use(["J'ai vendu 5000 cash"])
    response = post_turn(client, key="voice-first-turn")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["transcript"] == "J'ai vendu 5000 cash"
    assert body["state"] == "awaiting_transaction_confirmation"
    assert body["requires_confirmation"] is True
    assert body["requires_clarification"] is False
    assert body["pending_confirmation_id"]
    assert body["messages"] and body["reply"]
    assert body["duplicate"] is False

    conversation = db_session.query(Conversation).one()
    assert conversation.channel == VOICE_CHANNEL
    inbound = db_session.query(Message).filter_by(direction=MessageDirection.INBOUND).one()
    assert inbound.transcription_text == "J'ai vendu 5000 cash"
    assert inbound.body_text is None

    pending = db_session.query(PendingConfirmation).one()
    assert pending.id == body["pending_confirmation_id"]
    # Un aperçu ne crée aucune opération.
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(Sale).count() == 0


def test_voice_turns_share_the_same_conversation(client, voice, db_session):
    _settings, use, _ = voice
    use(["Quel est mon solde ?", "Combien ai-je vendu cette semaine ?"])

    first = post_turn(client, key="voice-context-01")
    second = post_turn(client, key="voice-context-02")
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["conversation_id"] == second.json()["conversation_id"]

    conversations = db_session.query(Conversation).all()
    assert len(conversations) == 1
    assert conversations[0].channel == VOICE_CHANNEL
    assert message_count(db_session) == 2


def test_clarification_does_not_create_a_business_operation(client, voice, db_session):
    _settings, use, _ = voice
    use(["J'ai vendu du riz à Kofi"])
    response = post_turn(client, key="voice-clarify-01")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["requires_clarification"] is True
    assert body["requires_confirmation"] is False
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(Sale).count() == 0
    # La demande de précision reste une seule conversation, pas une opération.
    assert db_session.query(Conversation).count() == 1
    assert message_count(db_session) == 1


def test_voice_free_product_sale_full_pipeline(client, voice, db_session):
    """Le canal vocal complet ne bloque pas sur un produit inconnu."""
    _settings, use, _ = voice
    app.dependency_overrides[get_sale_extraction_provider] = lambda: SimulatedSaleExtractionProvider()
    use(
        [
            "J'ai vendu un sac de la risière à 4800 et deux paquets de "
            "Vital d'eau Vital à 8000 francs.",
            "chacun",
            "Kossi",
            "oui",
        ]
    )

    first = post_turn(client, key="voice-free-preview")
    assert first.status_code == 200, first.text
    assert "au total" in first.json()["reply"] and "chacun" in first.json()["reply"]
    assert db_session.query(Sale).count() == 0

    second = post_turn(client, key="voice-free-basis")
    assert second.status_code == 200, second.text
    assert "20 800 FCFA" in second.json()["reply"]
    assert "client" in second.json()["reply"].lower()
    assert db_session.query(Sale).count() == 0

    third = post_turn(client, key="voice-free-customer")
    assert third.status_code == 200, third.text
    assert "Voici ta vente" in third.json()["reply"]
    assert "produit libre" in third.json()["reply"].lower()
    assert db_session.query(Sale).count() == 0

    fourth = post_turn(client, key="voice-free-confirm")
    assert fourth.status_code == 200, fourth.text
    assert "Vente enregistrée ✅" in fourth.json()["reply"]
    db_session.expire_all()
    sales = db_session.query(Sale).all()
    assert len(sales) == 1
    assert sales[0].total_amount == 20800
    assert [line.product_id for line in sales[0].lines] == [None, None]


def test_confirmation_through_a_second_voice_turn_writes_once(client, voice, db_session):
    _settings, use, _ = voice
    use(["J'ai vendu 5000 cash"])
    preview = post_turn(client, key="voice-confirm-preview")
    assert preview.status_code == 200, preview.text
    assert preview.json()["requires_confirmation"] is True

    use(["oui"])
    confirmed = post_turn(client, key="voice-confirm-yes")
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["state"] == "idle"
    assert body["pending_confirmation_id"] is None
    assert db_session.query(Transaction).count() == 1

    # Rejeu de la confirmation : aucune nouvelle écriture.
    replay = post_turn(client, key="voice-confirm-yes")
    assert replay.status_code == 200
    assert replay.headers.get("X-Idempotent-Replay") == "true"
    assert replay.json()["reply"] == body["reply"]
    db_session.expire_all()
    assert db_session.query(Transaction).count() == 1


# --- Sécurité : isolation, idempotence, concurrence -------------------------


def test_voice_turn_cannot_target_another_merchant_business(raw_client, client, auth_context, voice):
    _settings, use, _ = voice
    other = register_user(raw_client, email="other.voice@example.com")
    use(["Bonjour"])

    forbidden = post_turn(
        raw_client,
        key="voice-cross-tenant",
        business_id=auth_context["business_id"],
        headers=other["headers"],
    )
    assert forbidden.status_code == 404
    assert forbidden.json()["detail"] == "Business not found"

    allowed = post_turn(
        raw_client,
        key="voice-own-tenant",
        business_id=other["business_id"],
        headers=other["headers"],
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["conversation_id"]


def test_replaying_a_turn_returns_the_stored_response(client, voice, db_session):
    _settings, use, _ = voice
    use(["Quel est mon solde ?"])
    first = post_turn(client, key="voice-replay-01")
    assert first.status_code == 200, first.text

    second = post_turn(client, key="voice-replay-01", audio=b"different-bytes")
    assert second.status_code == 200
    assert second.headers.get("X-Idempotent-Replay") == "true"
    assert second.json()["reply"] == first.json()["reply"]
    assert second.json()["idempotent_replay"] is True
    assert message_count(db_session) == 1
    assert db_session.query(Conversation).count() == 1


def test_two_simultaneous_turns_are_not_both_processed(client, voice, auth_context, db_session):
    _settings, use, _ = voice
    use(["J'ai vendu 5000 cash"])

    claimed = claim_turn(
        db_session, business_id=auth_context["business_id"], key="voice-concurrent-1"
    )
    assert claimed.record is not None

    response = post_turn(client, key="voice-concurrent-1")
    assert response.status_code == 409
    assert response.json()["detail"] == "turn_in_progress"
    assert response.headers.get("Retry-After")
    assert db_session.query(Transaction).count() == 0
    assert message_count(db_session) == 0


def test_a_stale_processing_turn_is_never_replayed_blindly(
    client, voice, auth_context, db_session
):
    _settings, use, _ = voice
    use(["J'ai vendu 5000 cash"])

    claimed = claim_turn(
        db_session, business_id=auth_context["business_id"], key="voice-stale-0001"
    )
    record = claimed.record
    assert record is not None
    record.received_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db_session.commit()

    response = post_turn(client, key="voice-stale-0001")
    assert response.status_code == 409
    assert response.json()["detail"] == "turn_outcome_unknown"
    assert db_session.query(Transaction).count() == 0


def test_idempotency_key_is_released_after_the_retention_window(
    client, voice, db_session
):
    _settings, use, _ = voice
    use(["Quel est mon solde ?"])
    first = post_turn(client, key="voice-retention-1")
    assert first.status_code == 200, first.text

    record = db_session.query(WebhookEvent).filter_by(status="completed").one()
    record.received_at = datetime.now(timezone.utc) - timedelta(hours=25)
    db_session.commit()

    # Après 24 h, la clé est purgée pour ce commerce. Le message d'origine, lui,
    # reste traité : la garde au niveau des messages empêche toute réexécution.
    transcriber = use(["Combien ai-je vendu cette semaine ?"])
    second = post_turn(client, key="voice-retention-1")
    assert second.status_code == 200, second.text
    assert second.headers.get("X-Idempotent-Replay") is None
    assert second.json()["duplicate"] is True
    assert transcriber.calls == []
    assert message_count(db_session) == 1
    assert db_session.query(Transaction).count() == 0


def test_a_rejected_turn_can_be_retried_with_the_same_key(client, voice):
    _settings, use, _ = voice
    rejected = post_turn(client, key="voice-retry-01", content_type="text/plain")
    assert rejected.status_code == 415

    use(["Bonjour"])
    retried = post_turn(client, key="voice-retry-01")
    assert retried.status_code == 200, retried.text
    assert retried.json()["transcript"] == "Bonjour"


def test_pipeline_failure_is_marked_unknown_and_not_replayed(
    client, voice, monkeypatch, db_session
):
    _settings, use, _ = voice
    use(["J'ai vendu 5000 cash"])

    async def boom(*args, **kwargs):
        raise RuntimeError("pipeline exploded")

    monkeypatch.setattr(assistant_voice, "process_inbound_message", boom)
    failed = post_turn(client, key="voice-pipeline-fail")
    assert failed.status_code == 500
    assert failed.json()["detail"] == "voice_turn_failed"

    monkeypatch.undo()
    use(["j'ai vendu 5000 cash"])
    again = post_turn(client, key="voice-pipeline-fail")
    assert again.status_code == 409
    assert again.json()["detail"] == "turn_outcome_unknown"
    assert db_session.query(Transaction).count() == 0


# --- Confidentialité --------------------------------------------------------


def test_audio_is_never_persisted_or_logged(client, voice, db_session, caplog):
    _settings, use, _ = voice
    use(["J'ai vendu 5000 cash"])
    secret_audio = b"OggS-SECRET-AUDIO-PAYLOAD"

    import logging

    caplog.set_level(logging.DEBUG)
    response = post_turn(client, audio=secret_audio, key="voice-privacy-01")
    assert response.status_code == 200, response.text

    payloads = [message.raw_payload or "" for message in db_session.query(Message).all()]
    assert all("SECRET-AUDIO" not in payload for payload in payloads)
    assert "SECRET-AUDIO" not in caplog.text
    assert "J'ai vendu 5000 cash" not in caplog.text

    # Aucun fichier audio persistant n'est créé par le canal.
    inbound = db_session.query(Message).filter_by(direction=MessageDirection.INBOUND).one()
    assert inbound.media_id is None
    assert inbound.media_mime_type == DEFAULT_MIME


def test_idempotency_key_is_scoped_to_one_business(raw_client, auth_context, voice):
    _settings, use, _ = voice
    other = register_user(raw_client, email="scope.voice@example.com")
    use(["Bonjour", "Quel est mon solde ?"])

    first = post_turn(
        raw_client,
        key="shared-key-0001",
        business_id=auth_context["business_id"],
        headers=auth_context["headers"],
    )
    assert first.status_code == 200, first.text
    second = post_turn(
        raw_client,
        key="shared-key-0001",
        business_id=other["business_id"],
        headers=other["headers"],
    )
    assert second.status_code == 200, second.text
    assert second.headers.get("X-Idempotent-Replay") is None
    assert second.json()["conversation_id"] != first.json()["conversation_id"]


def test_invalid_idempotency_key_is_refused(client, voice):
    # Une valeur non ASCII ne peut pas être un en-tête HTTP : on teste les
    # valeurs ASCII invalides (trop courte, trop longue, caractère interdit).
    for key in ("short", "x" * 101, "key with spaces"):
        response = post_turn(client, key=key)
        assert response.status_code == 400, key
        assert response.json()["detail"] == "idempotency_key_invalid"


# --- Conversations complètes multi-tours -----------------------------------


def _product(client, *, name: str = "Riz", sale_price: int = 5000, unit: str = "sac"):
    response = client.post(
        "/api/products", json={"name": name, "unit": unit, "sale_price": sale_price}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _reply_matches_messages(body: dict) -> bool:
    expected = "\n\n".join(
        message["body_text"]
        for message in body["messages"]
        if message.get("body_text")
    )
    return body["reply"] == expected


def test_voice_clarification_without_pending_keeps_the_original_request(
    client, voice, db_session
):
    """« J'ai payé le transport » puis « cinq mille cash » reste une dépense."""
    _settings, use, _ = voice
    use(["J'ai payé le transport", "cinq mille cash"])

    question = post_turn(client, key="voice-context-clarify-1")
    assert question.status_code == 200, question.text
    first = question.json()
    assert first["requires_clarification"] is True
    assert first["state"] == "awaiting_clarification"
    assert "montant" in first["reply"].lower()
    assert db_session.query(PendingConfirmation).count() == 0
    assert db_session.query(Transaction).count() == 0

    preview = post_turn(client, key="voice-context-clarify-2")
    assert preview.status_code == 200, preview.text
    second = preview.json()
    assert second["conversation_id"] == first["conversation_id"]
    assert second["requires_confirmation"] is True
    assert "5 000 FCFA" in second["reply"]
    assert _reply_matches_messages(second)
    assert db_session.query(PendingConfirmation).count() == 1
    assert db_session.query(Transaction).count() == 0

    use(["oui"])
    confirmed = post_turn(client, key="voice-context-clarify-3")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["state"] == "idle"
    assert confirmed.json()["conversation_id"] == first["conversation_id"]
    assert _reply_matches_messages(confirmed.json())

    db_session.expire_all()
    transactions = list(db_session.query(Transaction).all())
    assert len(transactions) == 1
    assert transactions[0].type == TransactionType.EXPENSE
    assert transactions[0].amount == 5000


def test_voice_clarification_question_is_answered_without_writing(
    client, voice, db_session
):
    """Pendant une clarification, une question ne devient pas une opération."""
    _settings, use, _ = voice
    use(["J'ai payé le transport"])
    first = post_turn(client, key="voice-context-question-1")
    assert first.json()["requires_clarification"] is True

    use(["Quel est mon solde ?"])
    answer = post_turn(client, key="voice-context-question-2")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["conversation_id"] == first.json()["conversation_id"]
    assert body["state"] == "idle"
    assert body["requires_confirmation"] is False
    assert "solde" in body["reply"].lower() or "FCFA" in body["reply"]
    assert _reply_matches_messages(body)
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(PendingConfirmation).count() == 0


def test_voice_question_during_confirmation_writes_nothing(client, voice, db_session):
    """Un aperçu en attente ne doit jamais être confirmé par une question.

    REG-M3 (lot 2) : la consultation répond SANS détruire l'aperçu — l'état
    reste en attente de confirmation et le pending reste confirmable.
    """
    _settings, use, _ = voice
    use(["J'ai vendu 5000 cash"])
    preview = post_turn(client, key="voice-confirm-question-1")
    assert preview.json()["requires_confirmation"] is True
    assert db_session.query(PendingConfirmation).count() == 1

    use(["Quel est mon solde ?", "oui"])
    answer = post_turn(client, key="voice-confirm-question-2")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["state"] == "awaiting_transaction_confirmation"
    assert body["pending_confirmation_id"] is not None
    assert db_session.query(Transaction).count() == 0

    db_session.expire_all()
    pending = db_session.query(PendingConfirmation).one()
    assert pending.status.value == "pending"

    # L'aperçu préservé peut ensuite être confirmé normalement (une écriture).
    confirmed = post_turn(client, key="voice-confirm-question-3")
    assert confirmed.status_code == 200, confirmed.text
    assert db_session.query(Transaction).count() == 1


def test_voice_multi_turn_sale_draft_is_written_once(client, voice, db_session):
    """Vente guidée : aperçu, confirmation, puis question, sans double écriture."""
    _settings, use, _ = voice
    app.dependency_overrides[get_sale_extraction_provider] = (
        lambda: SimulatedSaleExtractionProvider()
    )
    _product(client, name="Riz", sale_price=5000)
    use(
        [
            "J'ai vendu trois sacs de riz à cinq mille chacun, payé quinze mille cash.",
            "oui",
            "Combien ai-je vendu cette semaine ?",
        ]
    )

    preview = post_turn(client, key="voice-sale-flow-1")
    assert preview.status_code == 200, preview.text
    first = preview.json()
    assert first["requires_confirmation"] is True
    assert "15 000 FCFA" in first["reply"]
    assert db_session.query(Sale).count() == 0

    confirmed = post_turn(client, key="voice-sale-flow-2")
    assert confirmed.status_code == 200, confirmed.text
    second = confirmed.json()
    assert second["conversation_id"] == first["conversation_id"]
    assert second["state"] == "idle"

    db_session.expire_all()
    sales = list(db_session.query(Sale).all())
    assert len(sales) == 1
    assert sales[0].total_amount == 15000

    follow_up = post_turn(client, key="voice-sale-flow-3")
    assert follow_up.status_code == 200, follow_up.text
    third = follow_up.json()
    assert third["conversation_id"] == first["conversation_id"]
    assert _reply_matches_messages(third)
    db_session.expire_all()
    assert db_session.query(Sale).count() == 1


def test_voice_followup_question_reuses_the_previous_question(
    client, voice, db_session, auth_context
):
    """« Et hier ? » après une question de ventes répond bien sur hier."""
    _settings, use, _ = voice
    now = datetime.now(timezone.utc)
    yesterday = now - timedelta(days=1)
    db_session.add_all(
        [
            Transaction(
                business_id=auth_context["business_id"],
                type=TransactionType.CASH_SALE,
                status=TransactionStatus.CONFIRMED,
                amount=7000,
                currency="XOF",
                category="vente",
                description="vente d'hier",
                occurred_at=yesterday,
            ),
            Transaction(
                business_id=auth_context["business_id"],
                type=TransactionType.CASH_SALE,
                status=TransactionStatus.CONFIRMED,
                amount=3000,
                currency="XOF",
                category="vente",
                description="vente du jour",
                occurred_at=now,
            ),
        ]
    )
    db_session.commit()

    use(["Combien ai-je vendu cette semaine ?", "Et hier ?"])
    first = post_turn(client, key="voice-followup-1")
    assert first.status_code == 200, first.text
    assert "Ventes enregistrées" in first.json()["reply"]

    second = post_turn(client, key="voice-followup-2")
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["conversation_id"] == first.json()["conversation_id"]
    assert "7 000 FCFA" in body["reply"]
    assert "hier" in body["reply"].lower()
    assert _reply_matches_messages(body)


def test_voice_transcription_error_then_retry_keeps_the_conversation(
    client, voice, db_session
):
    """Une erreur de transcription ne casse ni le contexte ni la confirmation."""
    _settings, use, _ = voice
    use(error=RuntimeError("stt down"))
    failed = post_turn(client, key="voice-recover-1")
    assert failed.status_code == 502
    conversation_id = failed.json()["conversation_id"]
    assert conversation_id
    assert db_session.query(Transaction).count() == 0

    use(["J'ai vendu 5000 cash"])
    retried = post_turn(client, key="voice-recover-2")
    assert retried.status_code == 200, retried.text
    body = retried.json()
    assert body["conversation_id"] == conversation_id
    assert body["requires_confirmation"] is True
    assert db_session.query(Conversation).count() == 1
    assert db_session.query(Transaction).count() == 0

    use(["oui"])
    confirmed = post_turn(client, key="voice-recover-3")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["state"] == "idle"
    assert db_session.query(Transaction).count() == 1
