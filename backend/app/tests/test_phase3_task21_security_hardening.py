import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app, validate_runtime_security
from app.tests.conftest import register_user


def test_unverified_user_cannot_access_private_dashboard_routes(raw_client):
    ctx = register_user(raw_client, email="unverified@example.com", password="Password123!", verify=False)
    headers = ctx["headers"]

    # /me remains accessible for active unverified user so client can see verification status
    me = raw_client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["user"]["is_verified"] is False

    private_gets = [
        "/api/transactions",
        "/api/conversations",
        "/api/pending-confirmations",
    ]
    for path in private_gets:
        r = raw_client.get(path, headers=headers)
        assert r.status_code == 403, (path, r.status_code, r.text)
        assert "verification" in r.json()["detail"].lower()

    sim = raw_client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22897000001", "text": "Bonjour"},
        headers=headers,
    )
    assert sim.status_code == 403
    assert "verification" in sim.json()["detail"].lower()


def test_production_rejects_missing_or_weak_auth_secret(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("OTP_HASH_SECRET", "otp-secret-production-1234567890abcdef")
    monkeypatch.setenv("AUTH_SECRET_KEY", "change-me-in-production")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            validate_runtime_security()
    finally:
        get_settings.cache_clear()

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_SECRET_KEY", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            validate_runtime_security()
    finally:
        get_settings.cache_clear()

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_SECRET_KEY", "short-secret")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            validate_runtime_security()
    finally:
        get_settings.cache_clear()

    # Strong secret + explicit production settings is accepted
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_SECRET_KEY", "a-very-strong-production-secret-key-123456")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")
    monkeypatch.setenv("EMAIL_PROVIDER", "smtp")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "BizSense <no-reply@example.com>")
    monkeypatch.setenv("PRIVACY_CONTACT_EMAIL", "privacy@example.com")
    monkeypatch.setenv("PROXY_SHARED_SECRET", "proxy-shared-secret-production-123456")
    # Un fournisseur WhatsApp réel est obligatoire en production.
    monkeypatch.setenv("WHATSAPP_PROVIDER", "cloud")
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-token-production-1234")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "0123456789abcdef")
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "EAAG-production-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("WHATSAPP_OTP_TEMPLATE_NAME", "bizsense_otp_auth")
    monkeypatch.setenv("OTP_HASH_SECRET", "otp-secret-production-1234567890abcdef")
    get_settings.cache_clear()
    try:
        validate_runtime_security()  # should not raise
    finally:
        get_settings.cache_clear()

    # Debug must be disabled in production
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DEBUG", "true")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            validate_runtime_security()
    finally:
        monkeypatch.setenv("DEBUG", "false")
        get_settings.cache_clear()

    # Wildcard CORS is rejected in production
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("CORS_ORIGINS", "*")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            validate_runtime_security()
    finally:
        monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")
        get_settings.cache_clear()


def test_dev_allows_default_secret(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AUTH_SECRET_KEY", "change-me-in-production")
    get_settings.cache_clear()
    try:
        validate_runtime_security()  # should not raise in dev
    finally:
        get_settings.cache_clear()


def test_multi_worker_rejected_by_runtime_guard(monkeypatch):
    # Les verrous conversationnels sont en mémoire processus : le runtime
    # doit refuser explicitement plus d'un worker au lieu de dégrader.
    from types import SimpleNamespace

    cfg = SimpleNamespace(app_env="development", whatsapp_provider="simulated")
    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    with pytest.raises(RuntimeError, match="exactly 1 worker"):
        validate_runtime_security(cfg)
    monkeypatch.setenv("WEB_CONCURRENCY", "1")
    validate_runtime_security(cfg)  # ne doit pas lever


def test_cross_owner_access_still_blocked(raw_client):
    a = register_user(raw_client, email="owner-a@example.com", password="Password123!")
    b = register_user(raw_client, email="owner-b@example.com", password="Password123!")

    sim = raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22898000001", "text": "Bonjour"}, headers=a["headers"])
    assert sim.status_code == 200
    conv_id = sim.json()["conversation"]["id"]
    raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22898000001", "text": "Vente 2000 cash"}, headers=a["headers"])
    raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22898000001", "text": "1"}, headers=a["headers"])

    txs_a = raw_client.get("/api/transactions", headers=a["headers"]).json()
    assert len(txs_a) >= 1
    tx_id = txs_a[0]["id"]

    assert raw_client.get(f"/api/transactions/{tx_id}", headers=b["headers"]).status_code == 404
    assert raw_client.get(f"/api/conversations/{conv_id}", headers=b["headers"]).status_code == 404
    assert raw_client.get(f"/api/conversations?business_id={a['business_id']}", headers=b["headers"]).status_code == 404
    assert raw_client.get(f"/api/transactions?business_id={a['business_id']}", headers=b["headers"]).status_code == 404


def test_existing_routes_still_functional_for_verified_user(raw_client):
    ctx = register_user(raw_client, email="verified@example.com", password="Password123!")
    headers = ctx["headers"]
    assert raw_client.get("/health").status_code == 200
    sim = raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22899000001", "text": "Bonjour"}, headers=headers)
    assert sim.status_code == 200
    conv_id = sim.json()["conversation"]["id"]
    assert raw_client.get("/api/conversations", headers=headers).status_code == 200
    assert raw_client.get(f"/api/conversations/{conv_id}", headers=headers).status_code == 200
    assert raw_client.get("/api/transactions", headers=headers).status_code == 200
    assert raw_client.get("/api/pending-confirmations", headers=headers).status_code == 200


def test_production_weak_secret_blocks_app_startup(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_SECRET_KEY", "change-me-in-production")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            with TestClient(app):
                pass
    finally:
        get_settings.cache_clear()
