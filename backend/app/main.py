import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    ai_analyses,
    audit,
    auth,
    categories,
    conversations,
    customers,
    financial_accounts,
    health,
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
from app.core.config import get_settings
from app.db.session import init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

settings = get_settings()


def validate_runtime_security(cfg=None) -> None:
    s = cfg or get_settings()
    env = (s.app_env or "").lower()
    if env not in {"prod", "production"}:
        return

    secret = (s.auth_secret_key or "").strip()
    weak = {"", "change-me", "change-me-in-production", "secret", "dev-secret", "your-secret-key"}
    if secret in weak or len(secret) < 32:
        raise RuntimeError(
            "AUTH_SECRET_KEY must be set to a strong non-default value when APP_ENV is production."
        )
    if bool(getattr(s, "debug", False)):
        raise RuntimeError("DEBUG must be false when APP_ENV is production.")
    origins = [o.strip() for o in (getattr(s, "cors_origins", "") or "").split(",") if o.strip()]
    if any(o == "*" for o in origins) or not origins:
        raise RuntimeError("CORS_ORIGINS must be explicit and non-empty when APP_ENV is production.")
    email_provider = (getattr(s, "email_provider", "") or "console").lower()
    if email_provider != "smtp":
        raise RuntimeError(
            "EMAIL_PROVIDER must be smtp in production; console mode cannot deliver "
            "verification or password-reset emails."
        )
    if not (
        (getattr(s, "smtp_host", "") or "").strip()
        and (getattr(s, "smtp_from", "") or "").strip()
    ):
        raise RuntimeError("SMTP_HOST and SMTP_FROM must be configured when EMAIL_PROVIDER=smtp.")

    whatsapp_provider = (getattr(s, "whatsapp_provider", "") or "").strip().lower()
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
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)

app.include_router(health.router)
app.include_router(privacy.router)
app.include_router(auth.router)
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
    logger.info("BizSense AI backend started (%s)", settings.app_env)
