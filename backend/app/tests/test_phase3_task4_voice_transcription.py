import pytest

from app.api.deps import get_transcription_provider
from app.main import app
from app.transcription.base import TranscriptionError
from app.transcription.simulated import SimulatedTranscriptionProvider


def _sim(client, number, text=None, message_type="text", **extra):
    payload = {"from_number": number, "text": text, "message_type": message_type}
    payload.update(extra)
    return client.post("/api/simulate/whatsapp", json=payload)


@pytest.fixture
def with_transcription_provider():
    def _set(provider):
        app.dependency_overrides[get_transcription_provider] = lambda: provider
        return provider

    yield _set
    app.dependency_overrides.pop(get_transcription_provider, None)


def test_audio_transcribed_and_processed_through_pipeline(client, with_transcription_provider):
    with_transcription_provider(SimulatedTranscriptionProvider(text="J'ai vendu 5000 cash"))
    number = "+22872000001"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, message_type="audio", media_id="aud-1", media_mime_type="audio/ogg")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "confirmer" in body or "5 000" in body or "5000" in body
    assert client.get("/api/transactions").json() == []  # no write before confirmation

    r2 = _sim(client, number, "1")
    assert "enregistr" in r2.json()["outbound_messages"][0]["body_text"].lower()
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["amount"] == 5000
    assert txs[0]["payment_method"] == "cash"


def test_audio_transcription_empty(client, with_transcription_provider):
    with_transcription_provider(SimulatedTranscriptionProvider(text="   "))
    number = "+22872000002"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, message_type="audio", media_id="aud-empty", media_mime_type="audio/ogg")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "pas pu comprendre" in body or "renvoyer" in body or "écrire" in body
    assert client.get("/api/transactions").json() == []


def test_audio_unsupported_format(client, with_transcription_provider):
    with_transcription_provider(SimulatedTranscriptionProvider(text="vente 1000 cash"))
    number = "+22872000003"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, message_type="audio", media_id="aud-bad", media_mime_type="application/pdf")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "format audio" in body or "pris en charge" in body
    assert client.get("/api/transactions").json() == []


def test_audio_too_large(client, with_transcription_provider):
    with_transcription_provider(SimulatedTranscriptionProvider(text="vente 1000 cash"))
    number = "+22872000004"
    _sim(client, number, "Bonjour")
    r = _sim(
        client,
        number,
        message_type="audio",
        media_id="aud-big",
        media_mime_type="audio/ogg",
        media_size_bytes=20 * 1024 * 1024,
    )
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "volumineux" in body or "taille maximale" in body
    assert client.get("/api/transactions").json() == []


def test_audio_too_long_duration(client, with_transcription_provider):
    with_transcription_provider(SimulatedTranscriptionProvider(text="vente 1000 cash"))
    number = "+22872000005"
    _sim(client, number, "Bonjour")
    r = _sim(
        client,
        number,
        message_type="audio",
        media_id="aud-long",
        media_mime_type="audio/ogg",
        media_duration_seconds=600,
    )
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "trop long" in body or "durée maximale" in body
    assert client.get("/api/transactions").json() == []


def test_audio_transcription_provider_error(client, with_transcription_provider):
    with_transcription_provider(SimulatedTranscriptionProvider(error=TranscriptionError("boom")))
    number = "+22872000006"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, message_type="audio", media_id="aud-err", media_mime_type="audio/ogg")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "pas réussi" in body or "réessayer" in body or "écrit" in body
    assert client.get("/api/transactions").json() == []


def test_audio_transcription_needs_clarification_then_confirm(client, with_transcription_provider):
    # Missing payment method -> clarification, then confirm
    with_transcription_provider(SimulatedTranscriptionProvider(text="J'ai vendu 25000"))
    number = "+22872000007"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, message_type="audio", media_id="aud-clar", media_mime_type="audio/ogg")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "cash" in body or "mobile money" in body or "crédit" in body
    assert client.get("/api/transactions").json() == []

    r2 = _sim(client, number, "cash")
    assert "confirmer" in r2.json()["outbound_messages"][0]["body_text"].lower()
    _sim(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["amount"] == 25000


def test_audio_cancel_after_transcription(client, with_transcription_provider):
    with_transcription_provider(SimulatedTranscriptionProvider(text="Dépense 3000 transport cash"))
    number = "+22872000008"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, message_type="audio", media_id="aud-cancel", media_mime_type="audio/ogg")
    assert "confirmer" in r.json()["outbound_messages"][0]["body_text"].lower()
    r2 = _sim(client, number, "3")
    assert "annul" in r2.json()["outbound_messages"][0]["body_text"].lower()
    assert client.get("/api/transactions").json() == []


def test_audio_no_write_before_confirmation(client, with_transcription_provider):
    with_transcription_provider(SimulatedTranscriptionProvider(text="Vente 8000 mobile money"))
    number = "+22872000009"
    _sim(client, number, "Bonjour")
    _sim(client, number, message_type="audio", media_id="aud-nowrite", media_mime_type="audio/ogg")
    assert client.get("/api/transactions").json() == []
    pendings = client.get("/api/pending-confirmations?status=pending").json()
    assert len(pendings) == 1


def test_resume_conversation_after_transcription(client, with_transcription_provider):
    with_transcription_provider(SimulatedTranscriptionProvider(text="Vente 4000 cash"))
    number = "+22872000010"
    _sim(client, number, "Bonjour")
    _sim(client, number, message_type="audio", media_id="aud-resume", media_mime_type="audio/ogg")
    # Resume later and confirm
    r = _sim(client, number, "1")
    assert "enregistr" in r.json()["outbound_messages"][0]["body_text"].lower()
    assert len(client.get("/api/transactions").json()) == 1


def test_audio_not_configured_returns_existing_message(client):
    # No override -> default get_transcription_provider returns None
    number = "+22872000011"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, message_type="audio", media_id="aud-none", media_mime_type="audio/ogg")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"]
    assert "transcription vocale n'est pas encore configurée" in body


def test_audio_transcription_ellipsis_is_treated_as_empty(client, with_transcription_provider):
    """« ... » n'est pas un message : aucun tour ne doit être créé.

    Certains fournisseurs STT renvoient une ellipse pour un audio inaudible.
    La traiter comme du texte faisait boucler la clarification.
    """

    with_transcription_provider(SimulatedTranscriptionProvider(text="..."))
    number = "+22872000099"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, message_type="audio", media_id="aud-ellipsis", media_mime_type="audio/ogg")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "pas pu comprendre" in body or "renvoyer" in body or "écrire" in body
    assert client.get("/api/transactions").json() == []
