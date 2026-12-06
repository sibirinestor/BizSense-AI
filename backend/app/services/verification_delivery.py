"""Livraison OTP : Resend (e-mail) + Meta WhatsApp Cloud API.

Provider-independent ; aucun secret frontend ; aucun code OTP journalisé ;
aucune fallback silencieuse en production ; aucun envoi réel sans
credentials/template ; mode mock local uniquement.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

import httpx

from app.core.config import PRODUCTION_ENVS, STAGING_ENVS, Settings, get_settings
from app.integrations.whatsapp_cloud import WhatsAppCloudError, WhatsAppCloudProvider
from app.models.verification_request import CHANNEL_EMAIL, CHANNEL_WHATSAPP
from app.services.otp_service import IssuedOtp, OtpProviderUnavailable

logger = logging.getLogger(__name__)

RESEND_API_BASE_URL = "https://api.resend.com"
RESEND_EMAILS_ENDPOINT = f"{RESEND_API_BASE_URL}/emails"
DEFAULT_RESEND_TIMEOUT_SECONDS = 10.0

BIZSENSE_BRAND = "BizSense AI"
OTP_SUBJECT = "Votre code de vérification BizSense AI"


def _is_production(settings: Settings) -> bool:
    env = (settings.app_env or "").strip().lower()
    return env in PRODUCTION_ENVS or env in STAGING_ENVS


def _email_provider(settings: Settings) -> str:
    return (settings.email_provider or "console").strip().lower()


@dataclass(frozen=True)
class DeliveryResult:
    provider: str
    channel: str
    external_id: str | None = None


# ---------------------------------------------------------------------------
# E-mail Resend
# ---------------------------------------------------------------------------

def build_otp_email_text(code: str, ttl_seconds: int) -> str:
    minutes = max(1, ttl_seconds // 60)
    return (
        f"Bonjour,\n\n"
        f"Votre code de vérification {BIZSENSE_BRAND} est : {code}\n\n"
        f"Ce code expire dans {minutes} minute{'s' if minutes > 1 else ''}.\n"
        "Si vous n'êtes pas à l'origine de cette demande, ignorez cet e-mail.\n"
        "Ne partagez jamais ce code, même avec un agent BizSense AI.\n"
        "Pour votre sécurité, BizSense AI ne vous demandera jamais ce code par téléphone.\n"
    )


def build_otp_email_html(code: str, ttl_seconds: int) -> str:
    """Modèle e-mail responsive, sobre, cohérent BizSense AI."""
    minutes = max(1, ttl_seconds // 60)
    # `code` est numérique 6 chiffres ; jamais de HTML injecté.
    safe_code = "".join(ch for ch in code if ch.isdigit())[:6]
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{OTP_SUBJECT}</title>
</head>
<body style="margin:0;padding:0;background:#f5f6f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111827;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f5f6f7;padding:24px 0;">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#ffffff;border-radius:12px;border:1px solid #e5e7eb;overflow:hidden;">
<tr><td style="padding:24px 24px 8px 24px;">
<div style="font-size:18px;font-weight:700;color:#0f766e;">{BIZSENSE_BRAND}</div>
</td></tr>
<tr><td style="padding:8px 24px 0 24px;">
<h1 style="margin:12px 0 8px 0;font-size:20px;line-height:1.3;color:#111827;">Votre code de vérification</h1>
<p style="margin:0 0 16px 0;font-size:14px;line-height:1.5;color:#374151;">
Saisissez ce code pour vérifier votre identité. Il expire dans {minutes} minute{'s' if minutes > 1 else ''}.
</p>
</td></tr>
<tr><td style="padding:0 24px 16px 24px;" align="center">
<div style="display:inline-block;background:#f0fdfa;border:1px solid #99f6e4;border-radius:10px;padding:16px 24px;font-size:32px;letter-spacing:8px;font-weight:700;color:#0f766e;font-family:'SF Mono',Menlo,Consolas,monospace;">{safe_code}</div>
</td></tr>
<tr><td style="padding:0 24px 24px 24px;">
<p style="margin:0 0 8px 0;font-size:13px;line-height:1.5;color:#6b7280;">
Si vous n'êtes pas à l'origine de cette demande, ignorez cet e-mail.
</p>
<p style="margin:0 0 8px 0;font-size:13px;line-height:1.5;color:#6b7280;">
<strong>Ne partagez jamais ce code</strong>, même avec un agent BizSense AI.
</p>
<p style="margin:0;font-size:13px;line-height:1.5;color:#6b7280;">
Pour votre sécurité, BizSense AI ne vous demandera jamais ce code par téléphone.
</p>
</td></tr>
<tr><td style="padding:16px 24px;border-top:1px solid #e5e7eb;font-size:12px;color:#9ca3af;">
{BIZSENSE_BRAND} · Cet e-mail est transactionnel, aucune réponse n'est requise.
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""


class ResendEmailProvider:
    """Adaptateur Resend transactionnel OTP via HTTP fiable (httpx).

    Aucun secret journalisé ; aucun code OTP journalisé ; timeout ; erreurs
    HTTP/quota/configuration/indisponibilité normalisées ; jamais de fallback
    silencieux en production.
    """

    def __init__(
        self,
        *,
        api_key: str,
        from_email: str,
        reply_to: str | None = None,
        timeout_seconds: float = DEFAULT_RESEND_TIMEOUT_SECONDS,
        base_url: str = RESEND_API_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key or not from_email:
            raise OtpProviderUnavailable("Resend is not configured.")
        self.api_key = api_key
        self.from_email = from_email
        self.reply_to = (reply_to or "").strip() or None
        self.timeout_seconds = timeout_seconds
        self.base_url = base_url.rstrip("/")
        self._transport = transport

    async def send_otp_email(self, *, to: str, code: str, ttl_seconds: int) -> DeliveryResult:
        payload: dict = {
            "from": self.from_email,
            "to": [to],
            "subject": OTP_SUBJECT,
            "text": build_otp_email_text(code, ttl_seconds),
            "html": build_otp_email_html(code, ttl_seconds),
        }
        if self.reply_to:
            payload["reply_to"] = self.reply_to
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/emails"
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self._transport,
                follow_redirects=False,
            ) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            # Ne jamais logger le payload (contient le code). Aucun secret.
            logger.warning("Resend OTP delivery failed (network).")
            raise OtpProviderUnavailable("Verification email could not be sent.") from exc

        # Seul un 2xx prouve l'acceptation. Une redirection ou un 3xx n'est
        # jamais suivi : le fournisseur n'a pas confirmé l'envoi.
        if not 200 <= response.status_code < 300:
            if response.status_code == 429:
                logger.warning("Resend OTP quota/rate limited.")
            else:
                # Aucun détail fournisseur sensible renvoyé.
                logger.warning("Resend OTP delivery failed (status=%s).", response.status_code)
            raise OtpProviderUnavailable("Verification email could not be sent.")
        external_id = None
        try:
            data = response.json()
            if isinstance(data, dict):
                external_id = data.get("id")
        except ValueError:
            external_id = None
        return DeliveryResult(provider="resend", channel=CHANNEL_EMAIL, external_id=external_id)


class LocalMockOtpEmailProvider:
    """Mock local/test uniquement ; jamais de fallback silencieux en production."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_otp_email(self, *, to: str, code: str, ttl_seconds: int) -> DeliveryResult:
        # On enregistre la destination pour tests, pas dans les logs. Pas en DB.
        self.sent.append({"to": to, "ttl_seconds": ttl_seconds, "subject": OTP_SUBJECT})
        return DeliveryResult(provider="mock", channel=CHANNEL_EMAIL, external_id="mock")


async def send_otp_email(
    *,
    to: str,
    code: str,
    ttl_seconds: int,
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> DeliveryResult:
    cfg = settings or get_settings()
    api_key = (getattr(cfg, "resend_api_key", "") or "").strip()
    from_email = (getattr(cfg, "resend_from_email", "") or "").strip()
    reply_to = (getattr(cfg, "resend_reply_to", "") or "").strip() or None
    provider_name = _email_provider(cfg)

    # OTP e-mail via Resend (2xx strict, pas de redirection suivie).
    if provider_name == "resend":
        if not api_key or not from_email:
            raise OtpProviderUnavailable("Resend is not configured.")
        provider = ResendEmailProvider(
            api_key=api_key,
            from_email=from_email,
            reply_to=reply_to,
            timeout_seconds=float(getattr(cfg, "resend_timeout_seconds", DEFAULT_RESEND_TIMEOUT_SECONDS)),
            base_url=(getattr(cfg, "resend_api_base_url", "") or RESEND_API_BASE_URL),
            transport=transport,
        )
        return await provider.send_otp_email(to=to, code=code, ttl_seconds=ttl_seconds)

    # OTP e-mail via SMTP : un seul chemin d'envoi, jamais de fallback console
    # silencieux en production/staging.
    if provider_name == "smtp":
        from app.services.email_service import EmailDeliveryError, send_email

        try:
            await asyncio.to_thread(
                send_email,
                to=to,
                subject=OTP_SUBJECT,
                text_body=build_otp_email_text(code, ttl_seconds),
                html_body=build_otp_email_html(code, ttl_seconds),
                settings=cfg,
            )
        except EmailDeliveryError as exc:
            logger.warning("SMTP OTP delivery failed.")
            raise OtpProviderUnavailable("Verification email could not be sent.") from exc
        return DeliveryResult(provider="smtp", channel=CHANNEL_EMAIL)

    # Mode mock/console local uniquement ; jamais de fallback silencieux en production.
    if _is_production(cfg):
        raise OtpProviderUnavailable("Resend is not configured.")
    if provider_name in ("console", "mock", "test", "simulated"):
        mock = LocalMockOtpEmailProvider()
        return await mock.send_otp_email(to=to, code=code, ttl_seconds=ttl_seconds)

    raise OtpProviderUnavailable("Resend is not configured.")


# ---------------------------------------------------------------------------
# WhatsApp Meta Cloud API
# ---------------------------------------------------------------------------

def build_whatsapp_otp_components(code: str, *, button_index: int = 0) -> list[dict]:
    """Composants template Meta pour authentification OTP approuvée."""
    safe = "".join(ch for ch in code if ch.isdigit())[:6]
    return [
        {"type": "body", "parameters": [{"type": "text", "text": safe}]},
        {
            "type": "button",
            "sub_type": "url",
            "index": str(button_index),
            "parameters": [{"type": "text", "text": safe}],
        },
    ]


class LocalMockOtpWhatsAppProvider:
    """Mock local/test ; pas un envoi réel ; pas une simulation présentée comme réelle."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_otp_template(self, *, to: str, code: str, template_name: str, language_code: str) -> DeliveryResult:
        self.sent.append({"to": to, "template": template_name, "language": language_code})
        return DeliveryResult(provider="mock", channel=CHANNEL_WHATSAPP, external_id="mock")


async def send_otp_whatsapp(
    *,
    to: str,
    code: str,
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> DeliveryResult:
    cfg = settings or get_settings()
    provider_name = (cfg.whatsapp_provider or "simulated").strip().lower()

    if provider_name in ("cloud", "meta"):
        access_token = (cfg.whatsapp_access_token or "").strip()
        phone_number_id = (cfg.whatsapp_phone_number_id or "").strip()
        template_name = (getattr(cfg, "whatsapp_otp_template_name", "") or "").strip()
        language_code = (getattr(cfg, "whatsapp_otp_template_language", "fr") or "fr").strip()
        button_index = int(getattr(cfg, "whatsapp_otp_template_button_index", 0) or 0)

        if not access_token or not phone_number_id:
            raise OtpProviderUnavailable("WhatsApp delivery is not configured.")
        if not template_name:
            # Jamais d'envoi réel sans template d'authentification approuvée par Meta.
            raise OtpProviderUnavailable("WhatsApp OTP template is not configured.")

        provider = WhatsAppCloudProvider(
            access_token=access_token,
            phone_number_id=phone_number_id,
            api_version=cfg.whatsapp_api_version,
            base_url=cfg.whatsapp_graph_base_url,
            timeout_seconds=float(cfg.whatsapp_timeout_seconds),
            max_attempts=int(getattr(cfg, "whatsapp_max_attempts", 3)),
            retry_backoff_seconds=float(getattr(cfg, "whatsapp_retry_backoff_seconds", 0.5)),
            retry_max_backoff_seconds=float(getattr(cfg, "whatsapp_retry_max_backoff_seconds", 4.0)),
            transport=transport,
        )
        try:
            result = await provider.send_template(
                to=to,
                name=template_name,
                language_code=language_code,
                components=build_whatsapp_otp_components(code, button_index=button_index),
            )
        except WhatsAppCloudError as exc:
            logger.warning("WhatsApp OTP delivery failed.")
            raise OtpProviderUnavailable("Verification message could not be sent.") from exc
        except httpx.HTTPError as exc:
            logger.warning("WhatsApp OTP delivery failed (network).")
            raise OtpProviderUnavailable("Verification message could not be sent.") from exc
        return DeliveryResult(
            provider="whatsapp_cloud",
            channel=CHANNEL_WHATSAPP,
            external_id=result.get("external_message_id"),
        )

    # Simulated local ; pas de réseau ; pas présenté comme un envoi réel.
    if provider_name == "simulated":
        if _is_production(cfg):
            raise OtpProviderUnavailable("WhatsApp delivery is not configured.")
        mock = LocalMockOtpWhatsAppProvider()
        return await mock.send_otp_template(
            to=to, code=code, template_name="simulated", language_code="fr"
        )

    raise OtpProviderUnavailable("WhatsApp delivery is not configured.")


async def deliver_otp(
    issued: IssuedOtp,
    *,
    destination: str,
    settings: Settings | None = None,
    email_transport: httpx.AsyncBaseTransport | None = None,
    whatsapp_transport: httpx.AsyncBaseTransport | None = None,
) -> DeliveryResult:
    """Achemine le code vers le canal. Le code n'est jamais loggé/renvoyé."""
    if issued.channel == CHANNEL_EMAIL:
        return await send_otp_email(
            to=destination,
            code=issued.code,
            ttl_seconds=issued.expires_in,
            settings=settings,
            transport=email_transport,
        )
    if issued.channel == CHANNEL_WHATSAPP:
        return await send_otp_whatsapp(
            to=destination,
            code=issued.code,
            settings=settings,
            transport=whatsapp_transport,
        )
    raise OtpProviderUnavailable("Unsupported verification channel.")


async def deliver_whatsapp_otp(
    issued: IssuedOtp,
    *,
    destination: str,
    provider,
    settings: Settings | None = None,
) -> DeliveryResult | None:
    """Livre un OTP WhatsApp en réutilisant le template Cloud approuvé.

    En Cloud/Meta, ``deliver_otp`` impose le template d'authentification. En
    local/test, le fournisseur injecté est utilisé pour conserver le simulateur
    et l'exposition explicite du code dans les tests. Aucun fallback silencieux.
    """
    cfg = settings or get_settings()
    from app.messaging.baileys import BaileysGatewayError, BaileysGatewayProvider
    from app.services.phone_verification_service import build_verification_message

    if isinstance(provider, BaileysGatewayProvider):
        # Bot Baileys connecté : le code part en texte simple via la gateway,
        # sans template Meta. C'est le canal des comptes WhatsApp-first.
        try:
            await provider.send_text(
                destination,
                build_verification_message(issued.code, max(1, issued.expires_in // 60)),
            )
        except BaileysGatewayError as exc:
            logger.warning("Baileys OTP delivery failed.")
            raise OtpProviderUnavailable("Verification message could not be sent.") from exc
        return DeliveryResult(provider="baileys_gateway", channel=CHANNEL_WHATSAPP)

    provider_name = (cfg.whatsapp_provider or "").strip().lower()
    if provider_name in {"cloud", "meta"}:
        return await deliver_otp(issued, destination=destination, settings=cfg)

    await provider.send_text(
        destination,
        build_verification_message(issued.code, max(1, issued.expires_in // 60)),
    )
    return DeliveryResult(provider=type(provider).__name__, channel=CHANNEL_WHATSAPP)
