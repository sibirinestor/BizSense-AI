import base64

import httpx
import pytest

from app.core.config import Settings
from app.services.email_service import EmailDeliveryError, send_email


class _FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON body")
        return self._payload


def _gmail_settings(**overrides) -> Settings:
    values = {
        "email_provider": "gmail",
        "gmail_client_id": "client-id.apps.googleusercontent.com",
        "gmail_client_secret": "client-secret",
        "gmail_refresh_token": "refresh-token",
        "gmail_sender": "BizSense AI <no-reply@example.com>",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _send(settings: Settings):
    return send_email(
        to="merchant@example.com",
        subject="Code de vérification",
        text_body="Votre code est 123456",
        html_body="<p>Votre code est 123456</p>",
        settings=settings,
    )


def test_gmail_provider_refreshes_token_and_sends(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if url.endswith("/token"):
            return _FakeResponse(200, {"access_token": "ya29.test"})
        return _FakeResponse(200, {"id": "message-1"})

    monkeypatch.setattr(httpx, "post", fake_post)

    assert _send(_gmail_settings()) == "gmail"
    assert len(calls) == 2

    token_url, token_kwargs = calls[0]
    assert token_url == "https://oauth2.googleapis.com/token"
    assert token_kwargs["data"] == {
        "client_id": "client-id.apps.googleusercontent.com",
        "client_secret": "client-secret",
        "refresh_token": "refresh-token",
        "grant_type": "refresh_token",
    }
    assert token_kwargs["follow_redirects"] is False

    send_url, send_kwargs = calls[1]
    assert send_url == "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
    assert send_kwargs["headers"]["Authorization"] == "Bearer ya29.test"
    assert send_kwargs["follow_redirects"] is False

    mime = base64.urlsafe_b64decode(send_kwargs["json"]["raw"].encode("ascii")).decode(
        "utf-8"
    )
    assert "To: merchant@example.com" in mime
    assert "From: BizSense AI <no-reply@example.com>" in mime
    assert "Votre code est 123456" in mime


@pytest.mark.parametrize(
    "field",
    ["gmail_client_id", "gmail_client_secret", "gmail_refresh_token", "gmail_sender"],
)
def test_gmail_provider_requires_configuration(field):
    with pytest.raises(EmailDeliveryError, match="GMAIL_"):
        _send(_gmail_settings(**{field: ""}))


def test_gmail_invalid_grant_is_logged_without_secrets(monkeypatch, caplog):
    def fake_post(url, **kwargs):
        return _FakeResponse(
            400, {"error": "invalid_grant", "error_description": "Bad Request"}
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    with caplog.at_level("WARNING"):
        with pytest.raises(EmailDeliveryError):
            _send(_gmail_settings())

    text = caplog.text
    assert "status=400" in text
    assert "invalid_grant" in text
    assert "client-secret" not in text
    assert "refresh-token" not in text
    assert "merchant@example.com" not in text
    assert "123456" not in text


def test_gmail_send_rejection_is_not_reported_as_sent(monkeypatch, caplog):
    responses = [
        _FakeResponse(200, {"access_token": "ya29.test"}),
        _FakeResponse(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}),
    ]

    def fake_post(url, **kwargs):
        return responses.pop(0)

    monkeypatch.setattr(httpx, "post", fake_post)

    with caplog.at_level("WARNING"):
        with pytest.raises(EmailDeliveryError):
            _send(_gmail_settings())

    assert "status=429" in caplog.text
    assert "ya29.test" not in caplog.text
    assert "client-secret" not in caplog.text


def test_gmail_network_error_is_wrapped(monkeypatch):
    def fake_post(url, **kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(httpx, "post", fake_post)

    with pytest.raises(EmailDeliveryError):
        _send(_gmail_settings())
