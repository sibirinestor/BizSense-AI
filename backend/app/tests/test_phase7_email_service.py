import smtplib

import pytest

from app.core.config import Settings
from app.services.email_service import (
    EmailDeliveryError,
    send_email,
    send_password_reset_email,
)


class _FakeSMTP:
    sent: list = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host = host
        self.port = port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ehlo(self):
        return None

    def starttls(self, context=None):
        return None

    def login(self, username, password):
        return None

    def send_message(self, message):
        type(self).sent.append(message)


def test_console_provider_does_not_call_network():
    settings = Settings(email_provider="console")
    assert send_email(
        to="a@example.com",
        subject="Sujet",
        text_body="Corps",
        settings=settings,
    ) == "console"


def test_smtp_provider_sends_a_message(monkeypatch):
    _FakeSMTP.sent.clear()
    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)
    settings = Settings(
        email_provider="smtp",
        smtp_host="127.0.0.1",
        smtp_port=2525,
        smtp_starttls=False,
        smtp_from="BizSense <no-reply@example.com>",
    )
    mode = send_password_reset_email(
        to="merchant@example.com",
        token="reset-token",
        settings=settings,
    )
    assert mode == "smtp"
    assert len(_FakeSMTP.sent) == 1
    message = _FakeSMTP.sent[0]
    assert message["To"] == "merchant@example.com"
    assert "reset-token" in message.get_content()


def test_smtp_without_host_is_rejected():
    settings = Settings(email_provider="smtp", smtp_host="", smtp_from="")
    with pytest.raises(EmailDeliveryError):
        send_email(
            to="a@example.com",
            subject="Sujet",
            text_body="Corps",
            settings=settings,
        )


def test_smtp_logs_sanitized_error_without_secrets(monkeypatch, caplog):
    class _FailingSMTP(_FakeSMTP):
        def login(self, username, password):
            raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")

    monkeypatch.setattr(smtplib, "SMTP", _FailingSMTP)
    settings = Settings(
        email_provider="smtp",
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_username="bizsensecontact@gmail.com",
        smtp_password="super-secret-app-password",
        smtp_from="BizSense AI <bizsensecontact@gmail.com>",
        smtp_starttls=True,
        smtp_ssl=False,
    )
    with caplog.at_level("WARNING"):
        with pytest.raises(EmailDeliveryError):
            send_email(
                to="merchant@example.com",
                subject="Code OTP",
                text_body="Votre code est 123456",
                html_body="<p>Votre code est 123456</p>",
                settings=settings,
            )

    text = caplog.text
    assert "SMTPAuthenticationError" in text
    assert "smtp_code=535" in text
    assert "super-secret-app-password" not in text
    assert "merchant@example.com" not in text
    assert "123456" not in text


def test_smtp_refused_recipient_is_not_reported_as_sent(monkeypatch):
    class _RefusedSMTP(_FakeSMTP):
        def send_message(self, message):
            return {message["To"]: (550, b"recipient refused")}

    monkeypatch.setattr(smtplib, "SMTP", _RefusedSMTP)
    settings = Settings(
        email_provider="smtp",
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_from="BizSense AI <bizsensecontact@gmail.com>",
        smtp_starttls=True,
        smtp_ssl=False,
    )
    with pytest.raises(EmailDeliveryError):
        send_email(
            to="merchant@example.com",
            subject="Code OTP",
            text_body="Votre code est 123456",
            settings=settings,
        )
