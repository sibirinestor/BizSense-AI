from app.api.routes import auth as auth_routes
from app.core.config import get_settings


def _register(raw_client, email="reset@example.com", password="Password123!"):
    return raw_client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
            "display_name": "Reset",
            "business_name": "Boutique Reset",
            "accept_terms": True,
        },
    )


def _verify(raw_client, registration):
    token = registration.json()["verification_token"]
    return raw_client.post("/api/auth/verify", json={"token": token})


def test_registration_sends_verification_email(raw_client, monkeypatch):
    sent = {}

    def fake_send(*, to, token):
        sent["to"] = to
        sent["token"] = token

    monkeypatch.setattr(auth_routes, "send_verification_email", fake_send)
    resp = _register(raw_client, email="mail@example.com")
    assert resp.status_code == 200, resp.text
    assert sent["to"] == "mail@example.com"
    assert sent["token"] == resp.json()["verification_token"]
    assert resp.json()["verification_email_sent"] is True


def test_resend_verification_sends_a_new_email(raw_client, monkeypatch):
    resp = _register(raw_client, email="resend@example.com")
    assert resp.status_code == 200

    sent = {}

    def fake_send(*, to, token):
        sent["to"] = to
        sent["token"] = token

    monkeypatch.setattr(auth_routes, "send_verification_email", fake_send)
    auth_routes._resend_verification_last_sent.clear()
    resend = raw_client.post(
        "/api/auth/resend-verification", json={"email": "resend@example.com"}
    )
    assert resend.status_code == 200, resend.text
    assert sent["to"] == "resend@example.com"
    assert sent["token"]
    assert resend.json()["status"] == "ok"


def test_forgot_password_is_generic_for_unknown_email(raw_client, monkeypatch):
    calls = []
    monkeypatch.setattr(
        auth_routes,
        "send_password_reset_email",
        lambda **kwargs: calls.append(kwargs),
    )
    resp = raw_client.post(
        "/api/auth/forgot-password", json={"email": "nobody@example.com"}
    )
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert calls == []


def test_forgot_password_sends_reset_link_and_reset_works_once(raw_client, monkeypatch):
    reg = _register(raw_client, email="known@example.com")
    assert reg.status_code == 200
    assert _verify(raw_client, reg).status_code == 200

    old_login = raw_client.post(
        "/api/auth/login",
        json={"email": "known@example.com", "password": "Password123!"},
    )
    assert old_login.status_code == 200
    old_access_token = old_login.json()["access_token"]

    sent = {}

    def fake_reset(*, to, token):
        sent["to"] = to
        sent["token"] = token

    monkeypatch.setattr(auth_routes, "send_password_reset_email", fake_reset)
    forgot = raw_client.post(
        "/api/auth/forgot-password", json={"email": "known@example.com"}
    )
    assert forgot.status_code == 200
    assert forgot.json() == {"status": "ok"}
    assert "token" not in forgot.json()
    assert sent["to"] == "known@example.com"

    reset = raw_client.post(
        "/api/auth/reset-password",
        json={"token": sent["token"], "new_password": "NouveauPass123!"},
    )
    assert reset.status_code == 200, reset.text

    # Ancien mot de passe refusé, nouveau accepté.
    assert raw_client.post(
        "/api/auth/login",
        json={"email": "known@example.com", "password": "Password123!"},
    ).status_code == 401
    assert raw_client.post(
        "/api/auth/login",
        json={"email": "known@example.com", "password": "NouveauPass123!"},
    ).status_code == 200

    # Les jetons d'accès antérieurs au reset sont révoqués.
    me = raw_client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {old_access_token}"}
    )
    assert me.status_code == 401

    # Le jeton de reset ne peut pas être rejoué.
    replay = raw_client.post(
        "/api/auth/reset-password",
        json={"token": sent["token"], "new_password": "AutrePass123!"},
    )
    assert replay.status_code == 400
    assert replay.json()["detail"] == "Invalid or expired reset token"


def test_forgot_password_known_and_unknown_have_same_response(raw_client, monkeypatch):
    reg = _register(raw_client, email="same@example.com")
    assert reg.status_code == 200
    monkeypatch.setattr(
        auth_routes, "send_password_reset_email", lambda **kwargs: None
    )
    known = raw_client.post(
        "/api/auth/forgot-password", json={"email": "same@example.com"}
    )
    unknown = raw_client.post(
        "/api/auth/forgot-password", json={"email": "inconnu@example.com"}
    )
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json() == {"status": "ok"}


def test_resend_known_and_unknown_emails_have_same_production_response(
    raw_client, monkeypatch
):
    reg = _register(raw_client, email="enum@example.com")
    assert reg.status_code == 200

    secret = "proxy-shared-secret-production-123456"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PROXY_SHARED_SECRET", secret)
    monkeypatch.setenv("AUTH_SECRET_KEY", "a-very-strong-production-secret-key-123456")
    get_settings.cache_clear()
    raw_client.headers["X-BizSense-Proxy-Secret"] = secret
    try:
        auth_routes._resend_verification_last_sent.clear()
        known = raw_client.post(
            "/api/auth/resend-verification", json={"email": "enum@example.com"}
        )
        unknown = raw_client.post(
            "/api/auth/resend-verification", json={"email": "absent@example.com"}
        )
        assert known.status_code == unknown.status_code == 200
        assert known.json() == unknown.json() == {"status": "ok"}
    finally:
        raw_client.headers.pop("X-BizSense-Proxy-Secret", None)
        monkeypatch.setenv("APP_ENV", "test")
        monkeypatch.delenv("PROXY_SHARED_SECRET", raising=False)
        monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)
        get_settings.cache_clear()


def test_reset_password_rejects_invalid_and_short_tokens(raw_client):
    invalid = raw_client.post(
        "/api/auth/reset-password",
        json={"token": "not-a-token", "new_password": "NouveauPass123!"},
    )
    assert invalid.status_code == 400

    short = raw_client.post(
        "/api/auth/reset-password",
        json={"token": "not-a-token", "new_password": "court"},
    )
    assert short.status_code == 422
