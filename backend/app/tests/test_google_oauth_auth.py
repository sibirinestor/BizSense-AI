import logging

import httpx
import pytest
from sqlalchemy import select

from app.api.routes import auth as auth_routes
from app.core.config import Settings, load_settings
from app.models.merchant import Business, User

REDIRECT_URI = "http://127.0.0.1:5173/auth/google/callback"
CLIENT_ID = "client-id.apps.googleusercontent.com"
CLIENT_SECRET = "client-secret"
CODE = "test-code"
VERIFIER = "v" * 64


class _FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON body")
        return self._payload


def _install_google(
    monkeypatch,
    *,
    token_status=200,
    token_payload=None,
    userinfo_status=200,
    userinfo_payload=None,
):
    token_payload = (
        token_payload if token_payload is not None else {"access_token": "ya29.test"}
    )
    userinfo_payload = (
        userinfo_payload
        if userinfo_payload is not None
        else {
            "sub": "google-sub-1",
            "email": "google.merchant@example.com",
            "email_verified": True,
            "name": "Google Merchant",
        }
    )
    calls = []

    def fake_post(url, **kwargs):
        calls.append(("post", url, kwargs))
        return _FakeResponse(token_status, token_payload)

    def fake_get(url, **kwargs):
        calls.append(("get", url, kwargs))
        return _FakeResponse(userinfo_status, userinfo_payload)

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "get", fake_get)
    return calls


def _payload(**overrides):
    data = {
        "code": CODE,
        "code_verifier": VERIFIER,
        "redirect_uri": REDIRECT_URI,
        "accept_terms": True,
    }
    data.update(overrides)
    return data


@pytest.fixture()
def google_settings(monkeypatch):
    settings = Settings(
        _env_file=None,
        app_env="test",
        # Settings() construit directement ne passe pas par get_settings(), qui
        # génère le secret éphémère : sans cette valeur, l'inscription classique
        # du test ne peut pas signer son jeton de vérification.
        auth_secret_key="google-oauth-test-secret-key-with-32-bytes-min",
        google_oauth_client_id=CLIENT_ID,
        google_oauth_client_secret=CLIENT_SECRET,
        google_oauth_redirect_uri=REDIRECT_URI,
        google_oauth_token_url="https://oauth2.googleapis.com/token",
        google_oauth_userinfo_url="https://www.googleapis.com/oauth2/v3/userinfo",
    )
    monkeypatch.setattr(auth_routes, "load_settings", lambda: settings)
    return settings


def test_google_config_exposes_only_public_values(raw_client, google_settings):
    response = raw_client.get("/api/auth/google/config")

    assert response.status_code == 200
    assert response.json() == {
        "enabled": True,
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
    }
    assert CLIENT_SECRET not in response.text


def test_google_config_is_disabled_without_credentials(raw_client, monkeypatch):
    monkeypatch.setattr(
        auth_routes,
        "load_settings",
        lambda: Settings(_env_file=None, app_env="test"),
    )

    response = raw_client.get("/api/auth/google/config")

    assert response.status_code == 200
    assert response.json() == {"enabled": False, "client_id": "", "redirect_uri": ""}


def test_google_settings_are_reloaded_without_process_restart(monkeypatch):
    values = {
        "GOOGLE_OAUTH_CLIENT_ID": CLIENT_ID,
        "GOOGLE_OAUTH_CLIENT_SECRET": CLIENT_SECRET,
        "GOOGLE_OAUTH_REDIRECT_URI": REDIRECT_URI,
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    assert load_settings().google_oauth_client_id == CLIENT_ID

    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "rotated-client-id")
    assert load_settings().google_oauth_client_id == "rotated-client-id"


def test_google_signin_creates_a_verified_merchant(
    raw_client, db_session, google_settings, monkeypatch
):
    calls = _install_google(monkeypatch)

    response = raw_client.post("/api/auth/google", json=_payload())

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["created"] is True
    assert data["access_token"]
    assert len(calls) == 2

    method, url, kwargs = calls[0]
    assert method == "post"
    assert url == "https://oauth2.googleapis.com/token"
    assert kwargs["data"]["code"] == CODE
    assert kwargs["data"]["code_verifier"] == VERIFIER
    assert kwargs["data"]["redirect_uri"] == REDIRECT_URI
    assert kwargs["follow_redirects"] is False

    method, url, kwargs = calls[1]
    assert method == "get"
    assert url == "https://www.googleapis.com/oauth2/v3/userinfo"
    assert kwargs["headers"]["Authorization"] == "Bearer ya29.test"

    user = db_session.execute(
        select(User).where(User.email == "google.merchant@example.com")
    ).scalar_one()
    assert user.is_verified is True
    assert user.verified_at is not None
    assert user.hashed_password is None
    assert user.role.value == "merchant_owner"
    business = db_session.execute(
        select(Business).where(Business.owner_user_id == user.id)
    ).scalar_one()
    assert business.name == "Commerce de Google Merchant"


def test_google_signin_logs_in_an_existing_verified_user(
    raw_client, auth_context, google_settings, monkeypatch
):
    _install_google(
        monkeypatch,
        userinfo_payload={
            "sub": "google-sub-existing",
            "email": "merchant@example.com",
            "email_verified": True,
            "name": "Merchant",
        },
    )

    response = raw_client.post("/api/auth/google", json=_payload())

    assert response.status_code == 200, response.text
    assert response.json()["created"] is False
    assert response.json()["access_token"]


def test_google_signin_token_authenticates_the_session(
    raw_client, google_settings, monkeypatch
):
    _install_google(monkeypatch)

    response = raw_client.post("/api/auth/google", json=_payload())
    token = response.json()["access_token"]

    me = raw_client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    )

    assert me.status_code == 200, me.text
    assert me.json()["user"]["email"] == "google.merchant@example.com"
    assert me.json()["business_ids"]


def test_google_signin_requires_terms_before_creating_an_account(
    raw_client, db_session, google_settings, monkeypatch
):
    _install_google(monkeypatch)

    response = raw_client.post(
        "/api/auth/google", json=_payload(accept_terms=False)
    )

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "signup_required"
    assert detail["email"] == "google.merchant@example.com"
    assert detail["display_name"] == "Google Merchant"
    assert (
        db_session.execute(
            select(User).where(User.email == "google.merchant@example.com")
        ).scalar_one_or_none()
        is None
    )


def test_google_signin_rejects_an_unverified_existing_email(
    raw_client, google_settings, monkeypatch
):
    registration = raw_client.post(
        "/api/auth/register",
        json={
            "email": "unverified@example.com",
            "password": "Password123!",
            "display_name": "Unverified",
            "accept_terms": True,
        },
    )
    assert registration.status_code == 200, registration.text

    _install_google(
        monkeypatch,
        userinfo_payload={
            "sub": "google-sub-unverified",
            "email": "unverified@example.com",
            "email_verified": True,
            "name": "Unverified",
        },
    )

    response = raw_client.post("/api/auth/google", json=_payload())

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "email_verification_required"


def test_google_signin_rejects_an_unverified_google_email(
    raw_client, db_session, google_settings, monkeypatch
):
    _install_google(
        monkeypatch,
        userinfo_payload={
            "sub": "google-sub-not-verified",
            "email": "not-verified@example.com",
            "email_verified": False,
            "name": "Not Verified",
        },
    )

    response = raw_client.post("/api/auth/google", json=_payload())

    assert response.status_code == 401
    assert (
        db_session.execute(
            select(User).where(User.email == "not-verified@example.com")
        ).scalar_one_or_none()
        is None
    )


def test_google_signin_rejects_an_unexpected_redirect_uri(
    raw_client, google_settings, monkeypatch
):
    calls = _install_google(monkeypatch)

    response = raw_client.post(
        "/api/auth/google",
        json=_payload(redirect_uri="https://evil.example/callback"),
    )

    assert response.status_code == 400
    assert calls == []


def test_google_signin_is_unavailable_without_configuration(raw_client, monkeypatch):
    monkeypatch.setattr(
        auth_routes,
        "load_settings",
        lambda: Settings(_env_file=None, app_env="test"),
    )

    response = raw_client.post("/api/auth/google", json=_payload())

    assert response.status_code == 503


def test_google_token_rejection_is_logged_without_secrets(
    raw_client, google_settings, monkeypatch, caplog
):
    _install_google(
        monkeypatch,
        token_status=400,
        token_payload={"error": "invalid_grant", "error_description": "Bad Request"},
    )

    with caplog.at_level(logging.WARNING):
        response = raw_client.post("/api/auth/google", json=_payload())

    assert response.status_code == 401
    text = caplog.text
    assert "status=400" in text
    assert "invalid_grant" in text
    assert CLIENT_SECRET not in text
    assert CODE not in text
    assert VERIFIER not in text
    assert "google.merchant@example.com" not in text


def test_google_signin_sets_an_httponly_cookie_in_cookie_mode(
    raw_client, google_settings, monkeypatch
):
    _install_google(monkeypatch)

    response = raw_client.post(
        "/api/auth/google",
        json=_payload(),
        headers={"X-BizSense-Session-Mode": "cookie"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["access_token"] is None
    assert response.json()["token_type"] == "cookie"
    set_cookie = response.headers.get("set-cookie", "")
    assert "bizsense_session=" in set_cookie
    assert "HttpOnly" in set_cookie
