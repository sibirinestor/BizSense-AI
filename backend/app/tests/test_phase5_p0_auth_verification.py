import jwt
import pytest
from datetime import datetime, timedelta, timezone

from app.core.config import get_settings
from app.api.routes import auth as auth_routes


@pytest.fixture(autouse=True)
def clear_resend_state():
    auth_routes._resend_verification_last_sent.clear()
    yield
    auth_routes._resend_verification_last_sent.clear()


def _register(client, email="verify@example.com", password="Password123!"):
    return client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
            "display_name": "User",
            "business_name": "Biz",
            "accept_terms": True,
        },
    )


def test_register_exposes_token_in_dev(raw_client):
    resp = _register(raw_client, email="devtoken@example.com")
    assert resp.status_code == 200
    data = resp.json()
    assert data["verification_required"] is True
    assert data.get("verification_token")


def _enter_production_with_proxy(raw_client, monkeypatch) -> str:
    secret = "proxy-shared-secret-production-123456"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PROXY_SHARED_SECRET", secret)
    monkeypatch.setenv("AUTH_SECRET_KEY", "a-very-strong-production-secret-key-123456")
    get_settings.cache_clear()
    raw_client.headers["X-BizSense-Proxy-Secret"] = secret
    return secret


def _leave_production(raw_client, monkeypatch) -> None:
    raw_client.headers.pop("X-BizSense-Proxy-Secret", None)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("PROXY_SHARED_SECRET", raising=False)
    monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)
    get_settings.cache_clear()


def test_register_does_not_expose_token_in_production(raw_client, monkeypatch):
    _enter_production_with_proxy(raw_client, monkeypatch)
    try:
        resp = _register(raw_client, email="prodtoken@example.com")
        assert resp.status_code == 200
        data = resp.json()
        assert data["verification_required"] is True
        assert "verification_token" not in data
    finally:
        _leave_production(raw_client, monkeypatch)


def test_resend_verification_returns_generic_ok_for_unknown_email(raw_client):
    resp = raw_client.post("/api/auth/resend-verification", json={"email": "unknown@example.com"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_resend_verification_cooldown(raw_client):
    reg = _register(raw_client, email="cooldown@example.com")
    assert reg.status_code == 200

    first = raw_client.post("/api/auth/resend-verification", json={"email": "cooldown@example.com"})
    assert first.status_code == 200
    assert first.json()["status"] == "ok"

    second = raw_client.post("/api/auth/resend-verification", json={"email": "cooldown@example.com"})
    assert second.status_code == 429
    detail = second.json().get("detail")
    assert isinstance(detail, dict)
    assert detail.get("retry_after_seconds") >= 1


def test_resend_verification_does_not_expose_token_in_production(raw_client, monkeypatch):
    reg = _register(raw_client, email="prodresend@example.com")
    assert reg.status_code == 200

    _enter_production_with_proxy(raw_client, monkeypatch)
    try:
        # Clear cooldown so we can test the response shape.
        auth_routes._resend_verification_last_sent.clear()
        resp = raw_client.post("/api/auth/resend-verification", json={"email": "prodresend@example.com"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "verification_token" not in data
    finally:
        _leave_production(raw_client, monkeypatch)


def test_verify_expired_token_rejected(raw_client):
    reg = _register(raw_client, email="expired@example.com")
    assert reg.status_code == 200
    user_id = reg.json()["user"]["id"]
    settings = get_settings()
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": user_id, "iat": int((now - timedelta(hours=2)).timestamp()), "exp": int((now - timedelta(hours=1)).timestamp()), "type": "verify"},
        settings.auth_secret_key,
        algorithm=settings.auth_algorithm,
    )
    resp = raw_client.post("/api/auth/verify", json={"token": token})
    assert resp.status_code == 400
    assert "expir" in resp.json()["detail"].lower()


def test_verify_then_resend_returns_generic_ok(raw_client):
    reg = _register(raw_client, email="already@example.com")
    token = reg.json()["verification_token"]
    v = raw_client.post("/api/auth/verify", json={"token": token})
    assert v.status_code == 200

    auth_routes._resend_verification_last_sent.clear()
    resp = raw_client.post("/api/auth/resend-verification", json={"email": "already@example.com"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
