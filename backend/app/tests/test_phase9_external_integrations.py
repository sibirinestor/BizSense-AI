from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.api import deps
from app.core.config import Settings
from app.main import validate_runtime_security
from app.transcription.base import TranscriptionError
from app.transcription.openai_whisper import OpenAITranscriptionProvider


@pytest.fixture(autouse=True)
def _allow_transcription_models(monkeypatch):
    """C1 est testée dans test_ai_gateway ; ici on isole le transport HTTP."""
    monkeypatch.setattr(
        "app.services.ai_gateway.gateway.model_is_allowed", lambda provider, model: True
    )
    # REG-M32 : le contrôle par fonctionnalité est fail-closed ; ce fichier
    # teste le transport, pas la politique du registre.
    monkeypatch.setattr(
        "app.services.ai_gateway.gateway.model_allowed_for_feature",
        lambda model, feature: True,
    )


def _provider(handler, *, api_key: str = "test-transcription-key") -> OpenAITranscriptionProvider:
    return OpenAITranscriptionProvider(
        api_key=api_key,
        api_url="https://api.openai.test/v1/audio/transcriptions",
        model="gpt-4o-mini-transcribe",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )


def test_openai_request_is_multipart_with_extension_and_french_hint():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        seen["content_type"] = request.headers.get("content-type")
        seen["body"] = request.content
        return httpx.Response(200, json={"text": " J'ai vendu 5 000 cash ", "language": "fr"})

    result = asyncio.run(
        _provider(handler).transcribe(
            audio_bytes=b"fake-ogg-audio",
            mime_type="audio/ogg; codecs=opus",
            filename="media-123",
            language="fr",
        )
    )

    assert seen["url"] == "https://api.openai.test/v1/audio/transcriptions"
    assert seen["authorization"] == "Bearer test-transcription-key"
    assert str(seen["content_type"]).startswith("multipart/form-data; boundary=")
    body = seen["body"]
    assert b'name="model"' in body
    assert b"gpt-4o-mini-transcribe" in body
    assert b'name="language"' in body
    assert b"\r\nfr\r\n" in body
    assert b'filename="media-123.ogg"' in body
    assert b"audio/ogg" in body
    assert result.text == "J'ai vendu 5 000 cash"
    assert result.provider == "openai"
    assert result.language == "fr"


def test_openai_keeps_an_existing_filename_extension():
    seen: dict[str, bytes] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content
        return httpx.Response(200, json={"text": "Bonjour"})

    asyncio.run(
        _provider(handler).transcribe(
            audio_bytes=b"audio",
            mime_type="audio/mpeg",
            filename="note.mp3",
        )
    )

    assert b'filename="note.mp3"' in seen["body"]


@pytest.mark.parametrize("status_code", [401, 429, 500])
def test_openai_http_errors_do_not_leak_response_body_or_key(status_code):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            json={"error": "invalid key test-transcription-key raw upstream body"},
        )

    with pytest.raises(TranscriptionError) as exc:
        asyncio.run(
            _provider(handler).transcribe(
                audio_bytes=b"audio",
                mime_type="audio/ogg",
            )
        )

    message = str(exc.value)
    assert str(status_code) in message
    assert "test-transcription-key" not in message
    assert "raw upstream body" not in message


def test_openai_timeout_is_reported_as_transcription_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(TranscriptionError) as exc:
        asyncio.run(
            _provider(handler).transcribe(
                audio_bytes=b"audio",
                mime_type="audio/ogg",
            )
        )

    assert "timed out" in str(exc.value).lower()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json={"text": 123}),
        httpx.Response(200, json=["not-an-object"]),
    ],
)
def test_openai_invalid_payloads_are_rejected(response):
    provider = _provider(lambda request: response)

    with pytest.raises(TranscriptionError):
        asyncio.run(
            provider.transcribe(
                audio_bytes=b"audio",
                mime_type="audio/ogg",
            )
        )


def test_openai_without_key_returns_none_instead_of_crashing_every_webhook(monkeypatch):
    settings = SimpleNamespace(
        transcription_provider="openai",
        transcription_api_key="",
        stt_api_key="",
        transcription_api_url="https://api.openai.test/v1/audio/transcriptions",
        transcription_model="gpt-4o-mini-transcribe",
    )
    monkeypatch.setattr(deps, "get_settings", lambda: settings)

    assert deps.get_transcription_provider() is None


def test_openai_uses_the_legacy_stt_key_when_primary_key_is_blank(monkeypatch):
    settings = SimpleNamespace(
        transcription_provider="openai",
        transcription_api_key="   ",
        stt_api_key="legacy-test-key",
        transcription_api_url="https://api.openai.test/v1/audio/transcriptions",
        transcription_model="gpt-4o-mini-transcribe",
    )
    monkeypatch.setattr(deps, "get_settings", lambda: settings)

    provider = deps.get_transcription_provider()
    assert provider is not None
    assert provider.api_key == "legacy-test-key"


def _production_settings(**overrides) -> Settings:
    values = {
        "app_env": "production",
        "debug": False,
        "auth_secret_key": "a-very-strong-production-secret-key-123456",
        "cors_origins": "https://app.example.com",
        "email_provider": "smtp",
        "smtp_host": "smtp.example.com",
        "smtp_from": "BizSense <no-reply@example.com>",
        "privacy_contact_email": "privacy@example.com",
        "proxy_shared_secret": "proxy-shared-secret-production-123456",
        "whatsapp_provider": "cloud",
        "whatsapp_verify_token": "verify-token-production-1234",
        "whatsapp_app_secret": "0123456789abcdef",
        "whatsapp_access_token": "EAAG-production-token",
        "whatsapp_phone_number_id": "1234567890",
        "whatsapp_otp_template_name": "bizsense_otp_auth",
        "otp_hash_secret": "otp-secret-production-1234567890abcdef",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_production_rejects_placeholder_smtp_sender():
    with pytest.raises(RuntimeError, match="deliverable"):
        validate_runtime_security(
            _production_settings(smtp_from="BizSense <no-reply@bizsense.local>")
        )


def test_production_requires_gmail_credentials():
    with pytest.raises(RuntimeError, match="GMAIL_CLIENT_ID"):
        validate_runtime_security(
            _production_settings(
                email_provider="gmail",
                gmail_client_id="",
                gmail_client_secret="",
                gmail_refresh_token="",
                gmail_sender="",
            )
        )


def test_production_accepts_gmail_provider():
    validate_runtime_security(
        _production_settings(
            email_provider="gmail",
            gmail_client_id="client-id.apps.googleusercontent.com",
            gmail_client_secret="client-secret",
            gmail_refresh_token="refresh-token",
            gmail_sender="BizSense AI <no-reply@example.com>",
        )
    )


def test_production_requires_google_oauth_settings_together():
    with pytest.raises(RuntimeError, match="GOOGLE_OAUTH_CLIENT_SECRET"):
        validate_runtime_security(
            _production_settings(
                google_oauth_client_id="client-id.apps.googleusercontent.com",
            )
        )


def test_production_rejects_google_oauth_http_redirect():
    with pytest.raises(RuntimeError, match="HTTPS"):
        validate_runtime_security(
            _production_settings(
                google_oauth_client_id="client-id.apps.googleusercontent.com",
                google_oauth_client_secret="client-secret",
                google_oauth_redirect_uri="http://app.example.com/auth/google/callback",
            )
        )


def test_production_accepts_google_oauth_settings():
    validate_runtime_security(
        _production_settings(
            google_oauth_client_id="client-id.apps.googleusercontent.com",
            google_oauth_client_secret="client-secret",
            google_oauth_redirect_uri="https://app.example.com/auth/google/callback",
        )
    )


def test_production_rejects_rodium_without_key_or_model():
    with pytest.raises(RuntimeError, match="RODIUM_API_KEY"):
        validate_runtime_security(
            _production_settings(
                financial_analysis_provider="rodium",
                rodium_api_key="",
                rodium_model="configured-model",
            )
        )

    with pytest.raises(RuntimeError, match="RODIUM_MODEL"):
        validate_runtime_security(
            _production_settings(
                financial_analysis_provider="rodium",
                rodium_api_key="test-key",
                rodium_model="",
            )
        )

    validate_runtime_security(
        _production_settings(
            financial_analysis_provider="rodium",
            rodium_api_key="test-key",
            rodium_model="configured-model",
        )
    )


def test_production_rejects_openai_transcription_without_key():
    with pytest.raises(RuntimeError, match="TRANSCRIPTION_API_KEY"):
        validate_runtime_security(
            _production_settings(
                transcription_provider="openai",
                transcription_api_key="",
            )
        )

    # Clé présente, allowlist vide : démarrage OK (échec fermé à l'exécution).
    validate_runtime_security(
        _production_settings(
            transcription_provider="openai",
            transcription_api_key="test-key",
        )
    )

    # Allowlist renseignée mais modèle manquant : incohérence refusée.
    with pytest.raises(RuntimeError, match="must include"):
        validate_runtime_security(
            _production_settings(
                transcription_provider="openai",
                transcription_api_key="test-key",
                transcription_model="openai/gpt-transcribe",
                ai_gateway_allowed_models="openai:google/gemini-3.5-transcribe",
            )
        )

    # Configuration valide : clé + modèle présent dans l'allowlist.
    validate_runtime_security(
        _production_settings(
            transcription_provider="openai",
            transcription_api_key="test-key",
            transcription_model="openai/gpt-transcribe",
            ai_gateway_allowed_models="openai:openai/gpt-transcribe",
        )
    )


def test_production_rejects_rodium_transcription_inconsistent_allowlist():
    # Allowlist renseignée mais modèle STT manquant : refusé.
    with pytest.raises(RuntimeError, match="must include"):
        validate_runtime_security(
            _production_settings(
                transcription_provider="rodium",
                rodium_api_key="test-key",
                rodium_stt_model="google/gemini-3.5-transcribe",
                ai_gateway_allowed_models="rodium:google/gemini-3.8-flash",
            )
        )

    # Configuration valide.
    validate_runtime_security(
        _production_settings(
            transcription_provider="rodium",
            rodium_api_key="test-key",
            rodium_stt_model="google/gemini-3.5-transcribe",
            ai_gateway_allowed_models="rodium:google/gemini-3.5-transcribe",
        )
    )

    # Allowlist vide : démarrage OK (échec fermé à l'exécution).
    validate_runtime_security(
        _production_settings(
            transcription_provider="rodium",
            rodium_api_key="test-key",
            rodium_stt_model="google/gemini-3.5-transcribe",
            ai_gateway_allowed_models="",
        )
    )


def test_managed_postgres_urls_use_the_psycopg_driver():
    render_url = Settings(
        _env_file=None,
        database_url="postgres://user:pass@db.example.com:5432/bizsense?sslmode=require",
    ).sqlalchemy_database_url
    neon_url = Settings(
        _env_file=None,
        database_url="postgresql://user:pass@db.example.com/bizsense?sslmode=require",
    ).sqlalchemy_database_url

    assert render_url == (
        "postgresql+psycopg://user:pass@db.example.com:5432/bizsense?sslmode=require"
    )
    assert neon_url == (
        "postgresql+psycopg://user:pass@db.example.com/bizsense?sslmode=require"
    )


def test_explicit_psycopg_url_and_sqlite_path_are_unchanged():
    explicit = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://user:pass@db.example.com/bizsense",
    ).sqlalchemy_database_url
    sqlite_url = Settings(_env_file=None, database_url="sqlite:///./data/test.db").sqlalchemy_database_url

    assert explicit == "postgresql+psycopg://user:pass@db.example.com/bizsense"
    assert sqlite_url.startswith("sqlite:///")
    assert sqlite_url.endswith("/backend/data/test.db")
