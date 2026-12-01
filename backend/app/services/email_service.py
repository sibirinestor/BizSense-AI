"""Envoi d'e-mails transactionnels.

Deux modes explicites :
- ``console`` : développement uniquement, le contenu est journalisé ;
- ``smtp`` : livraison réelle via un serveur SMTP configuré.

Aucun secret SMTP n'est journalisé et une erreur de livraison ne doit jamais
révéler l'existence d'un compte.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

import httpx

from app.core.config import PRODUCTION_ENVS, STAGING_ENVS, Settings, get_settings

logger = logging.getLogger(__name__)


class EmailDeliveryError(RuntimeError):
    """La livraison a échoué sans exposer de secret."""


def send_email(
    *,
    to: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    settings: Settings | None = None,
) -> str:
    """Envoie un e-mail et retourne le mode utilisé.

    Lève ``EmailDeliveryError`` en cas d'échec SMTP. En mode console, aucun
    réseau n'est contacté et le corps est journalisé au niveau INFO.
    """
    cfg = settings or get_settings()
    provider = (cfg.email_provider or "console").strip().lower()
    env = (cfg.app_env or "").strip().lower()

    if provider == "console":
        if env in PRODUCTION_ENVS or env in STAGING_ENVS:
            raise EmailDeliveryError(
                "EMAIL_PROVIDER=console is not allowed in production or staging."
            )
        # Ne jamais journaliser le corps : il contient un jeton ou un code.
        logger.info("EMAIL CONSOLE to=%s subject=%s (content redacted)", to, subject)
        return "console"

    if provider == "resend":
        api_key = (getattr(cfg, "resend_api_key", "") or "").strip()
        from_email = (getattr(cfg, "resend_from_email", "") or "").strip()
        if not api_key or not from_email:
            raise EmailDeliveryError("RESEND_API_KEY and RESEND_FROM_EMAIL are required.")
        base_url = (getattr(cfg, "resend_api_base_url", "") or "https://api.resend.com").rstrip("/")
        payload = {
            "from": from_email,
            "to": [to],
            "subject": subject,
            "text": text_body,
        }
        reply_to = (getattr(cfg, "resend_reply_to", "") or "").strip()
        if reply_to:
            payload["reply_to"] = reply_to
        try:
            response = httpx.post(
                f"{base_url}/emails",
                json=payload,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                timeout=float(getattr(cfg, "resend_timeout_seconds", 10.0)),
                follow_redirects=False,
            )
        except httpx.HTTPError as exc:
            raise EmailDeliveryError("Email delivery failed.") from exc
        if not 200 <= response.status_code < 300:
            raise EmailDeliveryError("Email delivery failed.")
        return "resend"

    if provider != "smtp":
        raise EmailDeliveryError(
            "EMAIL_PROVIDER must be 'console', 'smtp' or 'resend'."
        )
    if not (cfg.smtp_host or "").strip() or not (cfg.smtp_from or "").strip():
        raise EmailDeliveryError("SMTP_HOST and SMTP_FROM are required when EMAIL_PROVIDER=smtp.")

    message = EmailMessage()
    message["From"] = cfg.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text_body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    timeout = float(cfg.smtp_timeout_seconds or 10.0)
    try:
        if cfg.smtp_ssl:
            with smtplib.SMTP_SSL(
                cfg.smtp_host,
                int(cfg.smtp_port),
                timeout=timeout,
                context=ssl.create_default_context(),
            ) as smtp:
                smtp.ehlo()
                if (cfg.smtp_username or "").strip():
                    smtp.login(cfg.smtp_username, cfg.smtp_password)
                if smtp.send_message(message):
                    raise EmailDeliveryError("Email delivery failed.")
        else:
            with smtplib.SMTP(cfg.smtp_host, int(cfg.smtp_port), timeout=timeout) as smtp:
                smtp.ehlo()
                if cfg.smtp_starttls:
                    smtp.starttls(context=ssl.create_default_context())
                    smtp.ehlo()
                if (cfg.smtp_username or "").strip():
                    smtp.login(cfg.smtp_username, cfg.smtp_password)
                if smtp.send_message(message):
                    raise EmailDeliveryError("Email delivery failed.")
    except (OSError, smtplib.SMTPException) as exc:
        smtp_code = getattr(exc, "smtp_code", None)
        logger.warning(
            "SMTP delivery failed (error_type=%s, smtp_code=%s, host=%s, port=%s, starttls=%s, ssl=%s).",
            type(exc).__name__,
            smtp_code,
            cfg.smtp_host,
            int(cfg.smtp_port),
            bool(cfg.smtp_starttls),
            bool(cfg.smtp_ssl),
        )
        raise EmailDeliveryError("Email delivery failed.") from exc
    return "smtp"


def _verification_link(token: str) -> str:
    base = (get_settings().frontend_app_url or "http://localhost:5173").rstrip("/")
    return f"{base}/?verify_token={token}"


def _reset_link(token: str) -> str:
    base = (get_settings().frontend_app_url or "http://localhost:5173").rstrip("/")
    return f"{base}/?reset_token={token}"


def send_verification_email(*, to: str, token: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    ttl_hours = int(cfg.verification_token_ttl_hours)
    return send_email(
        to=to,
        subject="Vérifiez votre compte BizSense AI",
        text_body=(
            "Bonjour,\n\n"
            "Pour activer votre compte BizSense AI, ouvrez ce lien :\n"
            f"{_verification_link(token)}\n\n"
            "Vous pouvez aussi saisir ce jeton dans l'écran de vérification :\n"
            f"{token}\n\n"
            f"Ce jeton expire dans {ttl_hours} heures. Si vous n'êtes pas à l'origine de cette "
            "inscription, ignorez cet e-mail.\n"
        ),
        settings=cfg,
    )


def send_password_reset_email(*, to: str, token: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    ttl_minutes = int(cfg.password_reset_token_ttl_minutes)
    return send_email(
        to=to,
        subject="Réinitialisez votre mot de passe BizSense AI",
        text_body=(
            "Bonjour,\n\n"
            "Une réinitialisation de mot de passe a été demandée pour votre compte.\n"
            f"Ouvrez ce lien pour choisir un nouveau mot de passe :\n{_reset_link(token)}\n\n"
            "Vous pouvez aussi saisir ce jeton dans l'écran de réinitialisation :\n"
            f"{token}\n\n"
            f"Ce jeton expire dans {ttl_minutes} minutes et ne peut être utilisé qu'une fois. "
            "Si vous n'êtes pas à l'origine de cette demande, ignorez cet e-mail.\n"
        ),
        settings=cfg,
    )
