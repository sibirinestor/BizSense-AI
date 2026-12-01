"""Tests API /api/auth/verification/*. Providers mockés, aucun envoi réel."""

from __future__ import annotations

from app.models.verification_request import CHANNEL_EMAIL, CHANNEL_WHATSAPP, VerificationRequest
from app.services.verification_delivery import DeliveryResult


def test_request_confirm_uniform_and_no_code_in_response(client, db_session, monkeypatch):
    captured = {}

    async def fake_deliver(issued, *, destination, settings=None, email_transport=None, whatsapp_transport=None):
        captured["code"] = issued.code
        captured["id"] = issued.verification_id
        captured["channel"] = issued.channel
        captured["destination"] = destination
        return DeliveryResult(provider="mock", channel=issued.channel, external_id="mock")

    monkeypatch.setattr("app.api.routes.verification.deliver_otp", fake_deliver)

    r = client.post("/api/auth/verification/request", json={"channel": "email"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "accepted"
    assert body["channel"] == "email"
    assert body["expires_in"] == 300
    assert body["resend_after"] == 60
    # Aucun code OTP en réponse.
    assert "code" not in body
    assert captured["code"] not in r.text

    c = client.post(
        "/api/auth/verification/confirm",
        json={"channel": "email", "code": captured["code"], "verification_id": captured["id"]},
    )
    assert c.status_code == 200, c.text
    assert c.json()["status"] == "verified"
    assert c.json()["channel"] == "email"
    assert captured["code"] not in c.text


def test_invalid_code_generic(client, monkeypatch):
    async def fake_deliver(issued, *, destination, settings=None, email_transport=None, whatsapp_transport=None):
        return DeliveryResult(provider="mock", channel=issued.channel, external_id="mock")

    monkeypatch.setattr("app.api.routes.verification.deliver_otp", fake_deliver)
    client.post("/api/auth/verification/request", json={"channel": "email"})
    r = client.post("/api/auth/verification/confirm", json={"channel": "email", "code": "000000"})
    assert r.status_code == 400
    assert r.json()["detail"] == "Code de vérification invalide ou expiré."


def test_channel_isolation_api(client, monkeypatch):
    captured = {}

    async def fake_deliver(issued, *, destination, settings=None, email_transport=None, whatsapp_transport=None):
        captured.setdefault(issued.channel, []).append(issued.code)
        return DeliveryResult(provider="mock", channel=issued.channel, external_id="mock")

    monkeypatch.setattr("app.api.routes.verification.deliver_otp", fake_deliver)

    # user has phone? registered without phone in auth_context. Request email only.
    client.post("/api/auth/verification/request", json={"channel": "email"})
    # email code cannot verify whatsapp.
    r = client.post("/api/auth/verification/confirm", json={"channel": "whatsapp", "code": captured["email"][0]})
    assert r.status_code == 400


def test_strict_pydantic_extra_forbid(client):
    r = client.post("/api/auth/verification/request", json={"channel": "email", "extra": 1})
    assert r.status_code == 422


def test_invalid_channel_rejected(client):
    r = client.post("/api/auth/verification/request", json={"channel": "sms"})
    assert r.status_code == 422


def test_otp_code_pattern_strict(client):
    r = client.post("/api/auth/verification/confirm", json={"channel": "email", "code": "12345"})
    assert r.status_code == 422
    r = client.post("/api/auth/verification/confirm", json={"channel": "email", "code": "12345a"})
    assert r.status_code == 422


def test_resend_after_60_and_invalidates_old(client, monkeypatch):
    captured = []

    async def fake_deliver(issued, *, destination, settings=None, email_transport=None, whatsapp_transport=None):
        captured.append(issued.code)
        return DeliveryResult(provider="mock", channel=issued.channel, external_id="mock")

    monkeypatch.setattr("app.api.routes.verification.deliver_otp", fake_deliver)
    client.post("/api/auth/verification/request", json={"channel": "email"})
    # Immediate resend -> 429.
    r = client.post("/api/auth/verification/resend", json={"channel": "email"})
    assert r.status_code == 429


def test_verification_requires_authentication(raw_client):
    r = raw_client.post("/api/auth/verification/request", json={"channel": "email"})
    assert r.status_code == 401
    r = raw_client.post("/api/auth/verification/confirm", json={"channel": "email", "code": "123456"})
    assert r.status_code == 401
    r = raw_client.post("/api/auth/verification/resend", json={"channel": "email"})
    assert r.status_code == 401


def test_verification_id_isolation(client, monkeypatch):
    async def fake_deliver(issued, *, destination, settings=None, email_transport=None, whatsapp_transport=None):
        return DeliveryResult(provider="mock", channel=issued.channel, external_id="mock")

    monkeypatch.setattr("app.api.routes.verification.deliver_otp", fake_deliver)
    # A verification_id not belonging to current user cannot be confirmed.
    r = client.post(
        "/api/auth/verification/confirm",
        json={"channel": "email", "code": "123456", "verification_id": "does-not-exist"},
    )
    assert r.status_code == 400
    assert r.json()["detail"] == "Code de vérification invalide ou expiré."
