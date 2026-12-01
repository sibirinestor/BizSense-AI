"""Revue de sécurité OTP : purpose, deux phases, limites et fournisseurs.

Aucun appel réseau réel, aucune donnée réelle. Les transports HTTP sont mockés
et les secrets utilisés sont fictifs.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.rate_limit import RateLimitUnavailable
from app.main import validate_runtime_security
from app.models.enums import UserRole
from app.models.merchant import User
from app.models.verification_request import (
    CHANNEL_EMAIL,
    CHANNEL_WHATSAPP,
    PURPOSE_CHANGE_EMAIL,
    PURPOSE_CHANGE_PHONE,
    PURPOSE_LOGIN,
    PURPOSE_VERIFY_CHANNEL,
    STATUS_PENDING,
    STATUS_VERIFIED,
    VerificationRequest,
)
from app.services import otp_service
from app.services.otp_service import (
    OtpError,
    OtpProviderUnavailable,
    OtpRateLimitError,
    apply_email_change,
    confirm_otp,
    hash_ip,
    hash_otp,
    mark_channel_verified,
    normalize_code,
    request_otp,
)
from app.services.verification_delivery import (
    ResendEmailProvider,
    send_otp_email,
    send_otp_whatsapp,
)
from app.tests.conftest import register_user

UTC = timezone.utc


def _user(*, email: str | None = "otp-review@example.com", phone: str | None = "+22890000000") -> User:
    return User(
        id=uuid4().hex,
        email=email,
        phone_number=phone,
        phone_e164=phone,
        is_active=True,
        is_verified=False,
        role=UserRole.MERCHANT_OWNER,
        hashed_password=None,
    )


def _add(db, user: User) -> User:
    db.add(user)
    db.flush()
    return user


def _staging_settings(**overrides) -> Settings:
    values = {
        "app_env": "staging",
        "auth_secret_key": "auth-secret-production-1234567890abcdef",
        "otp_hash_secret": "otp-secret-production-1234567890abcdef",
        "cors_origins": "https://app.example.com",
        "email_provider": "smtp",
        "smtp_host": "smtp.example.com",
        "smtp_from": "BizSense <no-reply@example.com>",
        "privacy_contact_email": "privacy@example.com",
        "proxy_shared_secret": "proxy-secret-production-1234567890abcdef",
        "whatsapp_provider": "cloud",
        "whatsapp_verify_token": "verify-token-production-1234",
        "whatsapp_app_secret": "0123456789abcdef",
        "whatsapp_access_token": "EAAG-production-token",
        "whatsapp_phone_number_id": "1234567890",
        "whatsapp_otp_template_name": "bizsense_otp_auth",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


# ---------------------------------------------------------------------------
# Purpose, destination et preuve
# ---------------------------------------------------------------------------


def test_hash_binds_purpose_destination_and_verification_id():
    kwargs = {
        "verification_id": "v1",
        "channel": CHANNEL_EMAIL,
        "purpose": PURPOSE_VERIFY_CHANNEL,
        "destination_hash": "d1",
        "secret": b"test-secret",
    }
    baseline = hash_otp("123456", **kwargs)
    assert baseline == hash_otp("123456", **kwargs)
    assert baseline != hash_otp("123456", **{**kwargs, "purpose": PURPOSE_LOGIN})
    assert baseline != hash_otp("123456", **{**kwargs, "destination_hash": "d2"})
    assert baseline != hash_otp("123456", **{**kwargs, "verification_id": "v2"})
    assert baseline != hash_otp("123457", **kwargs)


def test_code_normalization_is_strictly_ascii_six_digits():
    assert normalize_code("123456") == "123456"
    for invalid in ("12345", "1234567", "12 34 56", "12-34-56", "１２３４５６"):
        assert normalize_code(invalid) == ""


def test_login_code_never_marks_a_channel_verified(db_session):
    user = _add(db_session, _user())
    issued = request_otp(
        db_session, user=user, channel=CHANNEL_EMAIL, purpose=PURPOSE_LOGIN
    )
    confirm_otp(
        db_session,
        user=user,
        channel=CHANNEL_EMAIL,
        code=issued.code,
        purpose=PURPOSE_LOGIN,
    )
    assert user.is_verified is False
    with pytest.raises(OtpError):
        mark_channel_verified(
            db_session, user=user, channel=CHANNEL_EMAIL, purpose=PURPOSE_LOGIN
        )
    # Aucune preuve verify_channel n'existe : l'appel direct reste refusé.
    with pytest.raises(OtpError):
        mark_channel_verified(
            db_session,
            user=user,
            channel=CHANNEL_EMAIL,
            purpose=PURPOSE_VERIFY_CHANNEL,
        )
    assert user.is_verified is False


def test_purpose_isolation_rejects_wrong_purpose_confirmation(db_session):
    user = _add(db_session, _user())
    issued = request_otp(
        db_session, user=user, channel=CHANNEL_EMAIL, purpose=PURPOSE_LOGIN
    )
    with pytest.raises(OtpError):
        confirm_otp(
            db_session,
            user=user,
            channel=CHANNEL_EMAIL,
            code=issued.code,
            purpose=PURPOSE_VERIFY_CHANNEL,
        )
    # Le code de login reste utilisable uniquement pour son propre purpose.
    confirm_otp(
        db_session,
        user=user,
        channel=CHANNEL_EMAIL,
        code=issued.code,
        purpose=PURPOSE_LOGIN,
    )


def test_change_purposes_require_pending_destination_and_matching_channel(db_session):
    user = _add(db_session, _user())
    with pytest.raises(OtpError):
        request_otp(
            db_session,
            user=user,
            channel=CHANNEL_EMAIL,
            purpose=PURPOSE_CHANGE_EMAIL,
        )
    with pytest.raises(OtpError):
        request_otp(
            db_session,
            user=user,
            channel=CHANNEL_EMAIL,
            purpose=PURPOSE_CHANGE_PHONE,
        )
    with pytest.raises(OtpError):
        request_otp(
            db_session,
            user=user,
            channel=CHANNEL_WHATSAPP,
            purpose=PURPOSE_CHANGE_EMAIL,
        )


def test_verified_proof_is_bound_to_the_current_destination(db_session):
    user = _add(db_session, _user())
    issued = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    confirm_otp(
        db_session,
        user=user,
        channel=CHANNEL_EMAIL,
        code=issued.code,
    )
    user.email = "different-address@example.com"
    db_session.flush()
    with pytest.raises(OtpError):
        mark_channel_verified(db_session, user=user, channel=CHANNEL_EMAIL)
    assert user.is_verified is False


# ---------------------------------------------------------------------------
# Changements de canal en deux phases
# ---------------------------------------------------------------------------


def test_email_change_keeps_old_address_until_new_code_is_proven(db_session):
    user = _add(db_session, _user(email="old@example.com"))
    user.pending_email = "new@example.com"
    db_session.flush()
    issued = request_otp(
        db_session,
        user=user,
        channel=CHANNEL_EMAIL,
        purpose=PURPOSE_CHANGE_EMAIL,
        destination="new@example.com",
    )
    confirm_otp(
        db_session,
        user=user,
        channel=CHANNEL_EMAIL,
        code=issued.code,
        purpose=PURPOSE_CHANGE_EMAIL,
    )
    # La preuve est consommée mais l'ancienne adresse reste active jusqu'à
    # l'application explicite du changement.
    assert user.email == "old@example.com"
    apply_email_change(db_session, user=user)
    assert user.email == "new@example.com"
    assert user.pending_email is None


def test_email_change_to_an_existing_address_is_rejected_atomically(db_session):
    user = _add(db_session, _user(email="old@example.com"))
    _add(db_session, _user(email="taken@example.com", phone=None))
    user.pending_email = "taken@example.com"
    db_session.flush()
    with pytest.raises(OtpError):
        apply_email_change(db_session, user=user)
    assert user.email == "old@example.com"
    assert user.pending_email == "taken@example.com"


def test_email_change_route_returns_generic_response_for_taken_address(
    client, raw_client, db_session, auth_context
):
    register_user(raw_client, email="already-used@example.com", verify=False)
    response = client.post(
        "/api/auth/email/change",
        json={"email": "already-used@example.com", "password": "Password123!"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "accepted"
    assert "code" not in body
    assert "already-used" not in response.text

    user = db_session.get(User, auth_context["user"]["id"])
    db_session.refresh(user)
    assert user.email == "merchant@example.com"
    assert user.pending_email is None


# ---------------------------------------------------------------------------
# Rate limiting fail-closed et par IP
# ---------------------------------------------------------------------------


def test_request_rate_limit_storage_failure_is_503_and_creates_nothing(
    db_session, monkeypatch
):
    user = _add(db_session, _user())

    def unavailable(*_args, **_kwargs):
        raise RateLimitUnavailable("database down")

    monkeypatch.setattr(otp_service, "consume_many", unavailable)
    with pytest.raises(OtpProviderUnavailable) as exc:
        request_otp(
            db_session,
            user=user,
            channel=CHANNEL_EMAIL,
            ip="203.0.113.10",
        )
    assert exc.value.status_code == 503
    assert (
        db_session.execute(select(func.count(VerificationRequest.id))).scalar_one() == 0
    )


def test_confirm_rate_limit_is_enforced_per_ip(db_session, monkeypatch):
    settings = Settings(
        _env_file=None,
        app_env="test",
        otp_hash_secret="test-otp-secret-for-review-1234567890",
        otp_confirm_attempts_per_hour_per_ip=1,
        otp_confirm_attempts_per_hour_per_destination=100,
    )
    monkeypatch.setattr(otp_service, "get_settings", lambda: settings)
    user = _add(db_session, _user())
    issued = request_otp(
        db_session,
        user=user,
        channel=CHANNEL_EMAIL,
        ip="203.0.113.11",
    )
    with pytest.raises(OtpError):
        confirm_otp(
            db_session,
            user=user,
            channel=CHANNEL_EMAIL,
            code="000000",
            verification_id=issued.verification_id,
            ip="203.0.113.11",
        )
    with pytest.raises(OtpRateLimitError):
        confirm_otp(
            db_session,
            user=user,
            channel=CHANNEL_EMAIL,
            code=issued.code,
            verification_id=issued.verification_id,
            ip="203.0.113.11",
        )


def test_hash_ip_never_stores_clear_ip():
    value = hash_ip("203.0.113.12", secret=b"test-secret")
    assert value != "203.0.113.12"
    assert len(value or "") == 64


# ---------------------------------------------------------------------------
# Plafonds et environnement
# ---------------------------------------------------------------------------


def test_otp_hard_caps_cannot_be_weakened_by_environment(monkeypatch):
    settings = Settings(
        _env_file=None,
        otp_ttl_seconds=99_999,
        otp_max_attempts=99,
        otp_resend_delay_seconds=1,
        phone_verification_code_ttl_minutes=99_999,
        phone_verification_max_attempts=99,
        phone_verification_resend_cooldown_seconds=1,
    )
    monkeypatch.setattr(otp_service, "get_settings", lambda: settings)
    assert otp_service._settings_limits() == (300, 5, 60)


@pytest.mark.parametrize(
    "overrides",
    [
        {"otp_hash_secret": ""},
        {"otp_hash_secret": "too-short"},
        {"otp_hash_secret": "auth-secret-production-1234567890abcdef"},
        {"whatsapp_provider": "simulated"},
        {"whatsapp_otp_template_name": ""},
        {"email_provider": "console"},
    ],
)
def test_staging_refuses_weak_or_simulated_configuration(overrides):
    with pytest.raises(RuntimeError):
        validate_runtime_security(_staging_settings(**overrides))


def test_staging_accepts_dedicated_secret_and_real_providers():
    validate_runtime_security(_staging_settings())


# ---------------------------------------------------------------------------
# Fournisseurs stricts
# ---------------------------------------------------------------------------


def _resend_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="production",
        email_provider="resend",
        resend_api_key="resend-test-key",
        resend_from_email="BizSense <no-reply@example.com>",
        resend_timeout_seconds=1.0,
    )


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(301, headers={"location": "https://evil.example/steal"}),
        httpx.Response(302, headers={"location": "https://evil.example/steal"}),
        httpx.Response(429, json={"error": "quota"}),
        httpx.Response(503, text="provider secret body"),
    ],
)
def test_resend_non_2xx_is_rejected_without_provider_leak(response):
    transport = httpx.MockTransport(lambda request: response)
    provider = ResendEmailProvider(
        api_key="resend-test-key",
        from_email="BizSense <no-reply@example.com>",
        base_url="https://api.resend.com",
        transport=transport,
    )
    with pytest.raises(OtpProviderUnavailable) as exc:
        asyncio.run(
            provider.send_otp_email(
                to="user@example.com", code="123456", ttl_seconds=300
            )
        )
    assert "secret" not in str(exc.value)
    assert "123456" not in str(exc.value)


def test_resend_timeout_is_normalized():
    def timeout_handler(request: httpx.Request):
        raise httpx.ReadTimeout("timeout", request=request)

    with pytest.raises(OtpProviderUnavailable):
        asyncio.run(
            send_otp_email(
                to="user@example.com",
                code="123456",
                ttl_seconds=300,
                settings=_resend_settings(),
                transport=httpx.MockTransport(timeout_handler),
            )
        )


def test_resend_missing_configuration_is_rejected():
    settings = Settings(
        _env_file=None,
        app_env="production",
        email_provider="resend",
        resend_api_key="",
        resend_from_email="",
    )
    with pytest.raises(OtpProviderUnavailable):
        asyncio.run(
            send_otp_email(
                to="user@example.com",
                code="123456",
                ttl_seconds=300,
                settings=settings,
            )
        )


def _whatsapp_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="production",
        whatsapp_provider="cloud",
        whatsapp_access_token="test-token",
        whatsapp_phone_number_id="1234567890",
        whatsapp_otp_template_name="bizsense_otp_auth",
        whatsapp_otp_template_language="fr",
        whatsapp_timeout_seconds=1.0,
        whatsapp_max_attempts=1,
    )


def test_whatsapp_cloud_rejects_non_2xx_without_provider_body():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(302, headers={"location": "https://evil.example"})
    )
    with pytest.raises(OtpProviderUnavailable) as exc:
        asyncio.run(
            send_otp_whatsapp(
                to="+22890000000",
                code="123456",
                settings=_whatsapp_settings(),
                transport=transport,
            )
        )
    assert "123456" not in str(exc.value)


def test_whatsapp_simulated_is_refused_in_staging():
    settings = Settings(
        _env_file=None,
        app_env="staging",
        whatsapp_provider="simulated",
    )
    with pytest.raises(OtpProviderUnavailable):
        asyncio.run(
            send_otp_whatsapp(
                to="+22890000000",
                code="123456",
                settings=settings,
            )
        )


def test_whatsapp_missing_template_never_sends():
    settings = _whatsapp_settings()
    settings.whatsapp_otp_template_name = ""
    with pytest.raises(OtpProviderUnavailable):
        asyncio.run(
            send_otp_whatsapp(
                to="+22890000000",
                code="123456",
                settings=settings,
            )
        )


# ---------------------------------------------------------------------------
# Contraintes de base
# ---------------------------------------------------------------------------


def _verification_row(user: User, **overrides) -> VerificationRequest:
    now = datetime.now(UTC)
    values = {
        "id": uuid4().hex,
        "user_id": user.id,
        "channel": CHANNEL_EMAIL,
        "purpose": PURPOSE_VERIFY_CHANNEL,
        "destination_hash": "a" * 64,
        "destination_masked": "o***@example.com",
        "ip_hash": "b" * 64,
        "otp_hash": "c" * 64,
        "status": STATUS_PENDING,
        "attempts": 0,
        "max_attempts": 5,
        "expires_at": now + timedelta(seconds=300),
        "last_sent_at": now,
        "resend_available_at": now + timedelta(seconds=60),
        "created_at": now,
        "updated_at": now,
    }
    values.update(overrides)
    return VerificationRequest(**values)


def _insert_expect_integrity_error(db, row: VerificationRequest) -> None:
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        return
    pytest.fail("La contrainte de base aurait dû refuser la ligne.")


@pytest.mark.parametrize(
    "overrides",
    [
        {"purpose": PURPOSE_CHANGE_PHONE},  # change_phone en canal email
        {"purpose": PURPOSE_CHANGE_EMAIL, "channel": CHANNEL_WHATSAPP},
        {"max_attempts": 6},
        {"attempts": 6, "max_attempts": 5},
        {"expires_at": datetime.now(UTC) - timedelta(seconds=1)},
        {"resend_available_at": datetime.now(UTC) - timedelta(seconds=1)},
        {"status": "unknown"},
    ],
)
def test_database_rejects_invalid_verification_rows(db_session, overrides):
    user = _add(db_session, _user())
    _insert_expect_integrity_error(db_session, _verification_row(user, **overrides))


def test_database_allows_only_one_pending_code_per_context(db_session):
    user = _add(db_session, _user())
    issued = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    pending = db_session.get(VerificationRequest, issued.verification_id)
    assert pending is not None
    duplicate = _verification_row(
        user,
        channel=pending.channel,
        purpose=pending.purpose,
        destination_hash=pending.destination_hash,
    )
    _insert_expect_integrity_error(db_session, duplicate)
    assert (
        db_session.execute(select(func.count(VerificationRequest.id))).scalar_one() == 1
    )


def test_verified_status_releases_the_unique_pending_slot(db_session):
    user = _add(db_session, _user())
    first = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    confirm_otp(
        db_session,
        user=user,
        channel=CHANNEL_EMAIL,
        code=first.code,
        verification_id=first.verification_id,
    )
    assert (
        db_session.get(VerificationRequest, first.verification_id).status
        == STATUS_VERIFIED
    )
    # Un nouveau code peut être émis après expiration du délai de renvoi.
    later = datetime.now(UTC) + timedelta(seconds=61)
    second = request_otp(
        db_session,
        user=user,
        channel=CHANNEL_EMAIL,
        now=later,
    )
    assert second.verification_id != first.verification_id
