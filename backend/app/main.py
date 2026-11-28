import asyncio
import logging
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from app.api.routes import (
    admin_auth,
    admin_businesses,
    admin_dashboard,
    admin_audit_logs,
    admin_integrations,
    admin_merchants,
    admin_roles,
    admin_settings,
    admin_transactions,
    admin_whatsapp,
    ai_analyses,
    audit,
    auth,
    categories,
    conversations,
    customers,
    financial_accounts,
    health,
    onboarding,
    pending_confirmations,
    privacy,
    products,
    receivables,
    reconciliations,
    reports,
    sales,
    simulate,
    transactions,
    whatsapp_status,
    whatsapp_webhook,
)
from app.api.routes.whatsapp_webhook import recover_pending_events
from app.core.config import KNOWN_ENVS, PRODUCTION_ENVS, get_settings
from app.db.session import init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

settings = get_settings()

# Origine du site publié (Cloudflare Pages). Elle doit rester autorisée même
# si CORS_ORIGINS a été configuré avant le déploiement du frontend.
PRODUCTION_WEB_ORIGINS = (
    "https://bizsense-ai.pages.dev",
    "https://bizsense-web.onrender.com",
)


def _cors_allowed_origins(cfg) -> list[str]:
    origins = list(cfg.cors_origin_list)
    candidates = (getattr(cfg, "frontend_app_url", "") or "", *PRODUCTION_WEB_ORIGINS)
    for candidate in candidates:
        parts = urlsplit(candidate)
        if parts.scheme in {"http", "https"} and parts.netloc:
            origin = f"{parts.scheme}://{parts.netloc}"
            if origin not in origins:
                origins.append(origin)
    return origins


def validate_runtime_security(cfg=None) -> None:
    s = cfg or get_settings()
    env = (s.app_env or "").strip().lower()
    if env not in KNOWN_ENVS:
        raise RuntimeError(
            f"APP_ENV={s.app_env!r} is not recognized; use production, staging "
            "or development/local/test."
        )
    whatsapp_provider = (getattr(s, "whatsapp_provider", "") or "").strip().lower()
    if whatsapp_provider not in {"simulated", "cloud", "meta"}:
        raise RuntimeError("WHATSAPP_PROVIDER must be one of: simulated, cloud, meta.")
    if env not in PRODUCTION_ENVS:
        return

    secret = (s.auth_secret_key or "").strip()
    weak = {"", "change-me", "change-me-in-production", "secret", "dev-secret", "your-secret-key"}
    if secret in weak or len(secret) < 32:
        raise RuntimeError(
            "AUTH_SECRET_KEY must be set to a strong non-default value when APP_ENV is production."
        )
    if bool(getattr(s, "debug", False)):
        raise RuntimeError("DEBUG must be false when APP_ENV is production.")
    if (getattr(s, "auth_algorithm", "HS256") or "HS256").strip().upper() != "HS256":
        raise RuntimeError("AUTH_ALGORITHM must be HS256.")
    origins = [o.strip() for o in (getattr(s, "cors_origins", "") or "").split(",") if o.strip()]
    if any(o == "*" for o in origins) or not origins:
        raise RuntimeError("CORS_ORIGINS must be explicit and non-empty when APP_ENV is production.")
    email_provider = (getattr(s, "email_provider", "") or "console").lower()
    if email_provider != "smtp":
        logger.warning(
            "EMAIL_PROVIDER=%s in production; console mode cannot deliver "
            "verification or password-reset emails.",
            email_provider,
        )
    smtp_from = (getattr(s, "smtp_from", "") or "").strip()
    smtp_host = (getattr(s, "smtp_host", "") or "").strip()
    if email_provider == "smtp" and (not smtp_host or not smtp_from):
        logger.warning(
            "SMTP_HOST/SMTP_FROM not fully configured in production; "
            "email delivery will fail until configured."
        )
    if email_provider == "smtp" and smtp_host and "@bizsense.local" in smtp_from.lower():
        raise RuntimeError("SMTP_FROM must use a real deliverable domain in production.")
    if not (getattr(s, "privacy_contact_email", "") or "").strip():
        raise RuntimeError(
            "PRIVACY_CONTACT_EMAIL must be configured in production: Meta requires "
            "a reachable contact on the privacy policy page."
        )

    if whatsapp_provider == "simulated":
        raise RuntimeError(
            "WHATSAPP_PROVIDER=simulated is not allowed in production: no real "
            "message can be delivered. Configure the WhatsApp Cloud API."
        )
    if whatsapp_provider in {"meta", "cloud"}:
        verify_token = (getattr(s, "whatsapp_verify_token", "") or "").strip()
        if verify_token in weak:
            raise RuntimeError(
                "WHATSAPP_VERIFY_TOKEN must be set to a non-default value in production."
            )
        if len((getattr(s, "whatsapp_app_secret", "") or "").strip()) < 16:
            raise RuntimeError("WHATSAPP_APP_SECRET must be configured in production.")
        if not (getattr(s, "whatsapp_access_token", "") or "").strip():
            raise RuntimeError("WHATSAPP_ACCESS_TOKEN must be configured in production.")
        if not (getattr(s, "whatsapp_phone_number_id", "") or "").strip():
            raise RuntimeError("WHATSAPP_PHONE_NUMBER_ID must be configured in production.")

    if (getattr(s, "financial_analysis_provider", "") or "none").strip().lower() == "rodium":
        if not (getattr(s, "rodium_api_key", "") or "").strip():
            raise RuntimeError(
                "RODIUM_API_KEY must be configured when FINANCIAL_ANALYSIS_PROVIDER=rodium."
            )
        if not (getattr(s, "rodium_model", "") or "").strip():
            raise RuntimeError(
                "RODIUM_MODEL must be configured when FINANCIAL_ANALYSIS_PROVIDER=rodium."
            )

    for setting in (
        "sale_extraction_provider",
        "transcription_provider",
        "message_understanding_provider",
    ):
        uses_rodium = (getattr(s, setting, "") or "").strip().lower() == "rodium"
        if uses_rodium and not (getattr(s, "rodium_api_key", "") or "").strip():
            raise RuntimeError(
                f"RODIUM_API_KEY must be configured when {setting.upper()}=rodium."
            )

    if (getattr(s, "transcription_provider", "") or "none").strip().lower() == "openai":
        transcription_key = (getattr(s, "transcription_api_key", "") or "").strip() or (
            getattr(s, "stt_api_key", "") or ""
        ).strip()
        if not transcription_key:
            raise RuntimeError(
                "TRANSCRIPTION_API_KEY must be configured when TRANSCRIPTION_PROVIDER=openai."
            )


app = FastAPI(title=settings.app_name, debug=settings.debug)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_allowed_origins(settings),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)

@app.middleware("http")
async def _limit_request_body(request, call_next):
    """Refuse les corps HTTP démesurés, y compris sans Content-Length fiable."""
    max_bytes = max(1, int(get_settings().max_request_body_bytes))
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > max_bytes:
                return JSONResponse(status_code=413, content={"detail": "Request body too large"})
        except (TypeError, ValueError):
            return JSONResponse(status_code=413, content={"detail": "Invalid Content-Length"})
    if request.method not in {"GET", "HEAD", "DELETE", "OPTIONS"}:
        body = await request.body()
        if len(body) > max_bytes:
            return JSONResponse(status_code=413, content={"detail": "Request body too large"})
    return await call_next(request)


@app.middleware("http")
async def _private_response_headers(request, call_next):
    """En-têtes sûrs, et aucun cache pour les réponses contenant des données.

    Les réponses `/api/*` contiennent des données financières et personnelles :
    elles ne doivent être stockées ni par un proxy, ni par un navigateur, ni
    par un CDN. `/privacy` est une page HTML statique sans données, mais elle
    reste marquée `no-store` par prudence.
    """
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api") or request.url.path.startswith("/privacy"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Pragma", "no-cache")
    return response


app.include_router(health.router)
app.include_router(privacy.router)
app.include_router(auth.router)
app.include_router(onboarding.router)
app.include_router(admin_auth.router)
app.include_router(admin_dashboard.router)
app.include_router(admin_merchants.router)
app.include_router(admin_businesses.router)
app.include_router(admin_transactions.router)
app.include_router(admin_whatsapp.router)
app.include_router(admin_integrations.router)
app.include_router(admin_audit_logs.router)
app.include_router(admin_roles.router)
app.include_router(admin_settings.router)
app.include_router(ai_analyses.router)
app.include_router(audit.router)
app.include_router(financial_accounts.router)
app.include_router(customers.router)
app.include_router(receivables.router)
app.include_router(reconciliations.router)
app.include_router(reports.router)
app.include_router(categories.router)
app.include_router(products.router)
app.include_router(sales.router)
app.include_router(simulate.router)
app.include_router(conversations.router)
app.include_router(pending_confirmations.router)
app.include_router(transactions.router)
app.include_router(whatsapp_webhook.router)
app.include_router(whatsapp_status.router)


@app.on_event("startup")
def on_startup() -> None:
    validate_runtime_security()
    init_db()
    # Reprend les messages WhatsApp acquittés mais non traités si Render a
    # redémarré le service. La tâche s'exécute après le démarrage, sans bloquer
    # les healthchecks.
    async def _recover_whatsapp() -> None:
        try:
            recovered = await recover_pending_events()
        except Exception:  # noqa: BLE001 - une reprise ne doit jamais tuer le service
            logger.exception("WhatsApp recovery failed")
            return
        if recovered:
            logger.info("Recovered %s WhatsApp message(s)", recovered)

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("No running event loop; WhatsApp recovery is skipped")
    else:
        loop.create_task(_recover_whatsapp())
    logger.info("BizSense AI backend started (%s)", settings.app_env)
