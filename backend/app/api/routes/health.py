import logging

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.services.ai_gateway.registry import model_is_verified
from app.services.schema_compat import check_schema_compatibility

logger = logging.getLogger(__name__)

router = APIRouter()

_WEAK_SECRETS = {
    "",
    "change-me",
    "change-me-in-production",
    "secret",
    "dev-secret",
    "your-secret-key",
}


def _is_set(value: str | None) -> bool:
    return bool((value or "").strip())


def _is_strong(value: str | None) -> bool:
    candidate = (value or "").strip()
    return candidate not in _WEAK_SECRETS and len(candidate) >= 32


def _is_usable_sender(value: str | None) -> bool:
    candidate = (value or "").strip().lower()
    return bool(candidate) and "@bizsense.local" not in candidate


def _is_public_url(value: str | None) -> bool:
    candidate = (value or "").strip().lower()
    return candidate.startswith(("http://", "https://")) and "localhost" not in candidate and "127.0.0.1" not in candidate


def _stt_model(settings, provider: str) -> str:
    if provider == "rodium":
        return (getattr(settings, "rodium_stt_model", "") or "").strip()
    if provider == "groq":
        return (getattr(settings, "groq_stt_model", "") or "").strip()
    if provider == "openai":
        return (getattr(settings, "transcription_model", "") or "").strip()
    return ""


def _stt_configured(settings, provider: str) -> bool:
    if provider in {"", "none", "disabled"}:
        return True
    if provider == "rodium":
        return _is_set(settings.rodium_api_key)
    if provider == "openai":
        return _is_set(settings.transcription_api_key) or _is_set(settings.stt_api_key)
    if provider == "groq":
        return _is_set(getattr(settings, "groq_api_key", ""))
    return False


def _transcription_fallback_names(settings, primary: str) -> list[str]:
    raw = (getattr(settings, "transcription_fallback_providers", "") or "").strip()
    names: list[str] = []
    for item in raw.split(","):
        name = item.strip().lower()
        if name not in {"rodium", "openai", "groq"} or name == primary:
            continue
        if name not in names:
            names.append(name)
    return names


@router.get("/health")
async def health() -> dict:
    """Liveness : le processus répond. Ne dépend d'aucune dépendance externe."""
    return {"status": "ok", "service": "bizsense-ai-backend"}


@router.get("/health/ready")
def readiness(response: Response) -> dict:
    """État de préparation, sans jamais exposer la valeur d'un secret.

    Readiness, distincte de la liveness ci-dessus : un service qui répond mais
    dont la base est injoignable ou dont le schéma est en retard sur le code
    n'est pas prêt à servir du trafic. Le code HTTP ne dépend que de la base
    (joignable **et** à la révision Alembic attendue) : un service sans
    WhatsApp reste joignable pour le web. Les intégrations sont signalées
    séparément pour savoir ce qui manque avant d'ouvrir le canal.
    """
    settings = get_settings()

    database_ok = False
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        database_ok = True
    except Exception as exc:  # noqa: BLE001 - le diagnostic ne doit jamais crasher
        logger.warning("Readiness database check failed (%s)", type(exc).__name__)

    # Lecture seule : la migration reste une décision humaine, jamais un effet
    # de bord d'un healthcheck. Court-circuit si la connexion vient d'échouer :
    # retenter une connexion doublerait le délai de la sonde lors d'une panne.
    schema_ok = check_schema_compatibility().ok if database_ok else False

    provider = (settings.whatsapp_provider or "").strip().lower()
    cloud = provider in {"cloud", "meta", "hybrid"}
    whatsapp_send = cloud and _is_set(settings.whatsapp_access_token) and _is_set(
        settings.whatsapp_phone_number_id
    )
    whatsapp_webhook = (
        cloud
        and _is_set(settings.whatsapp_app_secret)
        and _is_set(settings.whatsapp_verify_token)
        and settings.whatsapp_verify_token.strip() not in _WEAK_SECRETS
        and _is_set(settings.whatsapp_access_token)
        and _is_set(settings.whatsapp_phone_number_id)
    )

    rodium_providers = {
        (settings.financial_analysis_provider or "").strip().lower(),
        (settings.sale_extraction_provider or "").strip().lower(),
        (settings.transcription_provider or "").strip().lower(),
        (settings.message_understanding_provider or "").strip().lower(),
    }
    rodium_required = "rodium" in rodium_providers
    rodium_configured = (not rodium_required) or _is_set(settings.rodium_api_key)

    transcription_provider = (settings.transcription_provider or "").strip().lower()
    transcription_model = _stt_model(settings, transcription_provider)
    transcription_configured = _stt_configured(settings, transcription_provider)

    # Ne pas confondre clé présente (``configured``), modèle connu du catalogue
    # (``verified``) et paire explicitement autorisée (``allowed``). Un service
    # externe réellement disponible ne peut pas être prouvé sans appel réseau :
    # readiness ne fait aucun appel fournisseur.
    _allowed_pairs = {
        (access.strip().lower(), model.strip())
        for item in (getattr(settings, "ai_gateway_allowed_models", "") or "").split(",")
        if ":" in item
        for access, model in (item.split(":", 1),)
    }
    if transcription_provider in {"", "none", "disabled", "simulated"}:
        transcription_allowed = True
        transcription_model_verified = False
    else:
        transcription_model_verified = bool(
            transcription_model and model_is_verified(transcription_model)
        )
        transcription_allowed = bool(
            transcription_model_verified
            and (transcription_provider, transcription_model) in _allowed_pairs
        )

    fallback_providers = (
        _transcription_fallback_names(settings, transcription_provider)
        if transcription_provider in {"rodium", "openai", "groq"}
        else []
    )
    fallback_configured = bool(fallback_providers)
    fallback_ready = True
    for fallback_provider in fallback_providers:
        fallback_model = _stt_model(settings, fallback_provider)
        fallback_ready = fallback_ready and _stt_configured(
            settings, fallback_provider
        ) and bool(
            fallback_model
            and model_is_verified(fallback_model)
            and (fallback_provider, fallback_model) in _allowed_pairs
        )

    email_provider = (settings.email_provider or "").strip().lower()
    email_missing: list[str] = []
    if email_provider == "smtp":
        if not _is_set(settings.smtp_host):
            email_missing.append("SMTP_HOST")
        if not _is_usable_sender(settings.smtp_from):
            email_missing.append("SMTP_FROM")
        email_configured = not email_missing
    elif email_provider == "resend":
        if not _is_set(settings.resend_api_key):
            email_missing.append("RESEND_API_KEY")
        if not _is_usable_sender(settings.resend_from_email):
            email_missing.append("RESEND_FROM_EMAIL")
        email_configured = not email_missing
    elif email_provider == "gmail":
        for name, value in (
            ("GMAIL_CLIENT_ID", settings.gmail_client_id),
            ("GMAIL_CLIENT_SECRET", settings.gmail_client_secret),
            ("GMAIL_REFRESH_TOKEN", settings.gmail_refresh_token),
            ("GMAIL_SENDER", settings.gmail_sender),
        ):
            if not _is_set(value):
                email_missing.append(name)
        email_configured = not email_missing
    else:
        email_configured = email_provider == "console"
        if not email_configured:
            email_missing.append("EMAIL_PROVIDER")

    checks = {
        "database": database_ok,
        "schema": schema_ok,
        "auth_secret": _is_strong(settings.auth_secret_key),
        "whatsapp_cloud": cloud,
        "whatsapp_send": whatsapp_send,
        "whatsapp_webhook": whatsapp_webhook,
        "rodium": rodium_configured,
        "transcription": transcription_configured,
        "transcription_fallback": (not fallback_configured) or fallback_ready,
        "email": email_configured,
        "frontend_url": _is_public_url(settings.frontend_app_url),
        "privacy_contact": _is_set(settings.privacy_contact_email),
    }

    missing = [name for name, ok in checks.items() if not ok]
    ready = database_ok and schema_ok
    if not ready:
        response.status_code = 503

    return {
        "status": "ready" if ready else "degraded",
        "service": "bizsense-ai-backend",
        "environment": (settings.app_env or "").strip().lower(),
        "whatsapp_provider": provider or "simulated",
        "transcription_provider": transcription_provider or "none",
        "transcription_model": transcription_model or None,
        "transcription_configured": transcription_configured,
        "transcription_model_verified": transcription_model_verified,
        "transcription_allowed": transcription_allowed,
        "transcription_fallback_providers": fallback_providers,
        "transcription_fallback_configured": fallback_configured,
        "transcription_fallback_ready": fallback_ready,
        "checks": checks,
        "missing": missing,
        "email_missing": email_missing,
    }
