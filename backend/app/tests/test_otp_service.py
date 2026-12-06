"""Tests service OTP commun (e-mail + WhatsApp). Aucun appel réseau réel."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.core.config import Settings
from app.models.enums import UserRole
from app.models.merchant import User
from app.models.verification_request import (
    CHANNEL_EMAIL,
    CHANNEL_WHATSAPP,
    STATUS_CANCELLED,
    STATUS_LOCKED,
    STATUS_PENDING,
    STATUS_VERIFIED,
    VerificationRequest,
)
from app.services import otp_service
from app.services.otp_service import (
    OtpError,
    OtpProviderUnavailable,
    OtpRateLimitError,
    confirm_otp,
    generate_otp_code,
    hash_destination,
    hash_otp,
    mark_channel_verified,
    normalize_destination,
    request_otp,
    resend_otp,
)
from app.services.verification_delivery import (
    ResendEmailProvider,
    send_otp_email,
    send_otp_whatsapp,
)


def _user(email: str | None = "kossi@example.com", phone: str | None = "+22890000000") -> User:
    return User(
        id="u1",
        email=email,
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


def test_generate_otp_code_is_6_digits_csprng():
    codes = {generate_otp_code() for _ in range(200)}
    assert all(re.fullmatch(r"\d{6}", c) for c in codes)
    # CSPRNG : pas tous identiques.
    assert len(codes) > 1


def test_hash_otp_is_hmac_with_context_and_verification_id():
    secret = b"s"
    a = hash_otp("123456", verification_id="v1", channel="email", purpose="verify_channel", destination_hash="d", secret=secret)
    b = hash_otp("123456", verification_id="v1", channel="email", purpose="verify_channel", destination_hash="d", secret=secret)
    c = hash_otp("123456", verification_id="v2", channel="email", purpose="verify_channel", destination_hash="d", secret=secret)
    d = hash_otp("123456", verification_id="v1", channel="whatsapp", purpose="verify_channel", destination_hash="d", secret=secret)
    assert a == b
    assert a != c  # identifiant de vérification
    assert a != d  # canal / contexte
    assert len(a) == 64
    assert "123456" not in a


def test_no_clear_code_stored_in_db(db_session):
    user = _add(db_session, _user())
    issued = request_otp(db_session, user=user, channel=CHANNEL_EMAIL, ip="1.2.3.4")
    row = db_session.get(VerificationRequest, issued.verification_id)
    assert row is not None
    assert row.otp_hash != issued.code
    assert len(row.otp_hash) == 64
    # Aucune destination en clair ; empreinte.
    assert row.destination_hash != user.email
    assert user.email not in (row.destination_masked or "")
    assert row.status == STATUS_PENDING
    # IP non claire.
    assert row.ip_hash != "1.2.3.4"


def test_normalize_destination_email_and_e164():
    assert normalize_destination(CHANNEL_EMAIL, "  Kossi@Example.COM ") == "kossi@example.com"
    assert normalize_destination(CHANNEL_EMAIL, "not-an-email") is None
    assert normalize_destination(CHANNEL_WHATSAPP, "+22890000000") == "+22890000000"
    assert normalize_destination(CHANNEL_WHATSAPP, "90000000") == "+22890000000"  # local togolais identifiable
    assert normalize_destination(CHANNEL_WHATSAPP, "+22890") is None  # longueur invalide
    # Ne jamais supposer valide uniquement parce que commence +228.
    assert normalize_destination(CHANNEL_WHATSAPP, "+2289000000") is not None  # format E.164, pas "toujours +228"
    assert normalize_destination(CHANNEL_WHATSAPP, "not-a-phone") is None


def test_invalid_number_rejected(db_session):
    user = _add(db_session, _user(phone="not-a-number"))
    with pytest.raises(OtpError):
        request_otp(db_session, user=user, channel=CHANNEL_WHATSAPP)


def test_channel_isolation_email_cannot_verify_whatsapp(db_session):
    user = _add(db_session, _user())
    issued_email = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    issued_wa = request_otp(db_session, user=user, channel=CHANNEL_WHATSAPP)
    # Un code e-mail ne peut pas valider WhatsApp et vice versa.
    with pytest.raises(OtpError):
        confirm_otp(db_session, user=user, channel=CHANNEL_WHATSAPP, code=issued_email.code)
    with pytest.raises(OtpError):
        confirm_otp(db_session, user=user, channel=CHANNEL_EMAIL, code=issued_wa.code)
    assert db_session.get(VerificationRequest, issued_email.verification_id).status == STATUS_PENDING


def test_correct_code_success_and_one_time_use(db_session):
    user = _add(db_session, _user())
    issued = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    verified = confirm_otp(db_session, user=user, channel=CHANNEL_EMAIL, code=issued.code, verification_id=issued.verification_id)
    assert verified.channel == CHANNEL_EMAIL
    row = db_session.get(VerificationRequest, issued.verification_id)
    assert row.status == STATUS_VERIFIED
    # Rejeu impossible.
    with pytest.raises(OtpError):
        confirm_otp(db_session, user=user, channel=CHANNEL_EMAIL, code=issued.code, verification_id=issued.verification_id)


def test_invalid_code_generic_and_attempt_limit(db_session):
    user = _add(db_session, _user())
    issued = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    for _ in range(5):
        with pytest.raises(OtpError) as exc:
            confirm_otp(db_session, user=user, channel=CHANNEL_EMAIL, code="000000", verification_id=issued.verification_id)
        assert exc.value.message == otp_service.GENERIC_INVALID_MESSAGE
    row = db_session.get(VerificationRequest, issued.verification_id)
    assert row.attempts == 5
    assert row.status == STATUS_LOCKED
    # Code correct après lock impossible.
    with pytest.raises((OtpError, OtpRateLimitError)):
        confirm_otp(db_session, user=user, channel=CHANNEL_EMAIL, code=issued.code, verification_id=issued.verification_id)


def test_expired_code(db_session):
    user = _add(db_session, _user())
    issued = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    later = datetime.now(timezone.utc) + timedelta(seconds=301)
    with pytest.raises(OtpError):
        confirm_otp(db_session, user=user, channel=CHANNEL_EMAIL, code=issued.code, verification_id=issued.verification_id, now=later)


def test_resend_delay_60_and_invalidates_old(db_session):
    user = _add(db_session, _user())
    first = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    # Délai minimal 60 s avant renvoi.
    with pytest.raises(OtpRateLimitError):
        resend_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    # Après 60 s, renvoi invalide l'ancien code.
    later = datetime.now(timezone.utc) + timedelta(seconds=61)
    second = resend_otp(db_session, user=user, channel=CHANNEL_EMAIL, now=later)
    old = db_session.get(VerificationRequest, first.verification_id)
    assert old.status == STATUS_CANCELLED
    assert second.verification_id != first.verification_id
    # Ancien code invalide.
    with pytest.raises(OtpError):
        confirm_otp(db_session, user=user, channel=CHANNEL_EMAIL, code=first.code, verification_id=first.verification_id, now=later)


def test_rate_limit_by_user_destination_ip(db_session):
    user = _add(db_session, _user())
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    # 5 req/heure/user, en respectant le délai de renvoi de 60 s.
    for index in range(5):
        request_otp(
            db_session,
            user=user,
            channel=CHANNEL_EMAIL,
            ip="9.9.9.9",
            now=base + timedelta(seconds=61 * index),
        )
    with pytest.raises(OtpRateLimitError):
        request_otp(
            db_session,
            user=user,
            channel=CHANNEL_EMAIL,
            ip="9.9.9.9",
            now=base + timedelta(seconds=61 * 5),
        )


def test_mark_channel_verified_only_after_success(db_session):
    user = _add(db_session, _user())
    assert not user.is_verified
    issued = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    # Avant validation, non vérifié.
    assert not user.is_verified
    confirm_otp(db_session, user=user, channel=CHANNEL_EMAIL, code=issued.code, verification_id=issued.verification_id)
    mark_channel_verified(db_session, user=user, channel=CHANNEL_EMAIL)
    assert user.is_verified
    assert user.verified_at is not None


def test_mark_phone_verified(db_session):
    user = _add(db_session, _user())
    issued = request_otp(db_session, user=user, channel=CHANNEL_WHATSAPP)
    confirm_otp(db_session, user=user, channel=CHANNEL_WHATSAPP, code=issued.code, verification_id=issued.verification_id)
    mark_channel_verified(db_session, user=user, channel=CHANNEL_WHATSAPP)
    assert user.phone_verified_at is not None
    assert user.phone_verified_e164 == user.phone_e164
    assert user.phone_verification_method == "whatsapp_otp"


# ------------------------------ Provider tests ------------------------------

def test_resend_provider_missing_config():
    with pytest.raises(OtpProviderUnavailable):
        ResendEmailProvider(api_key="", from_email="x@y.z")


def test_resend_email_uses_resend_http_mock_no_real_send():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["json"] = request.content.decode()
        return httpx.Response(200, json={"id": "resend-id-1"})

    transport = httpx.MockTransport(handler)
    provider = ResendEmailProvider(api_key="test-key", from_email="BizSense AI <no-reply@example.com>", transport=transport)
    import asyncio
    result = asyncio.run(provider.send_otp_email(to="kossi@example.com", code="123456", ttl_seconds=300))
    assert result.provider == "resend"
    assert result.external_id == "resend-id-1"
    assert captured["url"].endswith("/emails")
    assert captured["auth"] == "Bearer test-key"
    assert "123456" in captured["json"]
    # Aucun secret renvoyé.


def test_resend_email_provider_http_error():
    transport = httpx.MockTransport(lambda r: httpx.Response(429, json={"error": "quota"}))
    provider = ResendEmailProvider(api_key="k", from_email="a@b.c", transport=transport)
    import asyncio
    with pytest.raises(OtpProviderUnavailable):
        asyncio.run(provider.send_otp_email(to="x@y.z", code="123456", ttl_seconds=300))


def test_send_otp_email_production_requires_resend():
    settings = Settings(app_env="production", auth_secret_key="s", email_provider="console", resend_api_key="", resend_from_email="")
    import asyncio
    with pytest.raises(OtpProviderUnavailable):
        asyncio.run(send_otp_email(to="x@y.z", code="123456", ttl_seconds=300, settings=settings))


def test_send_otp_email_local_mock_no_silent_prod():
    settings = Settings(app_env="development", auth_secret_key="s", email_provider="console", resend_api_key="", resend_from_email="")
    import asyncio
    result = asyncio.run(send_otp_email(to="x@y.z", code="123456", ttl_seconds=300, settings=settings))
    assert result.provider == "mock"


def test_send_otp_whatsapp_cloud_requires_creds_and_template():
    settings = Settings(app_env="production", auth_secret_key="s", whatsapp_provider="cloud", whatsapp_access_token="", whatsapp_phone_number_id="", whatsapp_otp_template_name="")
    import asyncio
    with pytest.raises(OtpProviderUnavailable):
        asyncio.run(send_otp_whatsapp(to="+22890000000", code="123456", settings=settings))


def test_send_otp_whatsapp_cloud_requires_template():
    settings = Settings(app_env="production", auth_secret_key="s", whatsapp_provider="cloud", whatsapp_access_token="tok", whatsapp_phone_number_id="pid", whatsapp_otp_template_name="")
    import asyncio
    with pytest.raises(OtpProviderUnavailable):
        asyncio.run(send_otp_whatsapp(to="+22890000000", code="123456", settings=settings))


def test_send_otp_whatsapp_simulated_local_no_real_send():
    settings = Settings(app_env="development", auth_secret_key="s", whatsapp_provider="simulated")
    import asyncio
    result = asyncio.run(send_otp_whatsapp(to="+22890000000", code="123456", settings=settings))
    assert result.provider == "mock"


def test_send_otp_whatsapp_cloud_uses_template_mock_transport():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["json"] = request.content.decode()
        captured["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"messages": [{"id": "wa-id-1"}]})

    transport = httpx.MockTransport(handler)
    settings = Settings(
        app_env="production",
        auth_secret_key="s",
        whatsapp_provider="cloud",
        whatsapp_access_token="tok",
        whatsapp_phone_number_id="pid",
        whatsapp_api_version="v26.0",
        whatsapp_otp_template_name="otp_verification",
        whatsapp_otp_template_language="fr",
    )
    import asyncio
    result = asyncio.run(send_otp_whatsapp(to="+22890000000", code="123456", settings=settings, transport=transport))
    assert result.provider == "whatsapp_cloud"
    assert result.external_id == "wa-id-1"
    assert '"type":"template"' in captured["json"].replace(" ", "")
    assert "otp_verification" in captured["json"]
    assert captured["auth"] == "Bearer tok"
    assert "123456" in captured["json"]


def test_deliver_whatsapp_otp_uses_baileys_gateway_before_cloud_template():
    """Bot Baileys connecté : le code part en texte via POST /send de la
    gateway, même quand le provider général est « cloud »."""
    import asyncio
    import json as _json

    from app.messaging.baileys import BaileysGatewayProvider
    from app.services.otp_service import IssuedOtp
    from app.services.verification_delivery import deliver_whatsapp_otp

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["json"] = _json.loads(request.content.decode())
        captured["auth"] = request.headers.get("x-bizsense-internal-token")
        return httpx.Response(200, json={"sent": True})

    provider = BaileysGatewayProvider(
        base_url="https://gateway.example.com",
        token="internal-token-xxxxxxxxxxxx",
        transport=httpx.MockTransport(handler),
    )
    settings = Settings(
        app_env="production",
        auth_secret_key="s",
        whatsapp_provider="cloud",
        whatsapp_access_token="tok",
        whatsapp_phone_number_id="pid",
        whatsapp_otp_template_name="otp_verification",
    )
    issued = IssuedOtp(
        verification_id="v1",
        code="654321",
        channel=CHANNEL_WHATSAPP,
        purpose="login",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        resend_available_at=datetime.now(timezone.utc),
        expires_in=300,
        resend_after=30,
    )
    result = asyncio.run(
        deliver_whatsapp_otp(issued, destination="+22890000000", provider=provider, settings=settings)
    )
    assert result.provider == "baileys_gateway"
    assert captured["path"] == "/send"
    assert captured["json"]["to_number"] == "+22890000000"
    assert "654321" in captured["json"]["text"]
    assert captured["auth"] == "internal-token-xxxxxxxxxxxx"


def test_concurrent_confirm_only_one_success(db_session):
    import threading
    from app.db.session import SessionLocal

    user = _add(db_session, _user())
    issued = request_otp(db_session, user=user, channel=CHANNEL_EMAIL)
    db_session.commit()

    results = []
    lock = threading.Lock()

    def worker():
        s = SessionLocal()
        try:
            try:
                confirm_otp(s, user=user, channel=CHANNEL_EMAIL, code=issued.code, verification_id=issued.verification_id)
                s.commit()
                outcome = "ok"
            except (OtpError, OtpRateLimitError):
                s.commit()
                outcome = "fail"
            except Exception:
                s.rollback()
                outcome = "err"
        finally:
            s.close()
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # Concurrence + rejeu : un seul succès, pas de double validation.
    assert results.count("ok") == 1, results
    assert "err" not in results, results
