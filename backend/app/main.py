import asyncio
import hmac
import logging
import os
from urllib.parse import parse_qs

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from app.api.routes import (
    admin_ai_usage,
    admin_auth,
    admin_businesses,
    admin_ai_analyses,
    admin_dashboard,
    admin_audit_logs,
    admin_integrations,
    admin_merchants,
    admin_roles,
    admin_platform,
    admin_superadmin,
    admin_settings,
    admin_support,
    admin_transactions,
    admin_whatsapp,
    ai_analyses,
    assistant_text,
    assistant_voice,
    audit,
    auth,
    business_team,
    categories,
    conversations,
    customers,
    documents,
    financial_accounts,
    health,
    intelligence,
    onboarding,
    pending_confirmations,
    privacy,
    products,
    receivables,
    reconciliations,
    reports,
    sales,
    simulate,
    suppliers,
    transactions,
    verification,
    whatsapp_status,
    whatsapp_webhook,
    internal_whatsapp,
)
from app.api.routes.whatsapp_webhook import WHATSAPP_WEBHOOK_PATHS, recover_pending_events
from app.core.config import KNOWN_ENVS, PRODUCTION_ENVS, STAGING_ENVS, get_settings
from app.core.logging_setup import setup_logging
from app.core.observability import install_observability
from app.db.session import init_db

settings = get_settings()
setup_logging(environment=settings.app_env)
logger = logging.getLogger(__name__)

def _cors_allowed_origins(cfg) -> list[str]:
    """CORS strictement piloté par CORS_ORIGINS, jamais par une liste figée."""
    return list(cfg.cors_origin_list)


def _missing_gmail_settings(s) -> list[str]:
    """Noms des réglages Gmail OAuth absents, jamais leurs valeurs."""
    checks = (
        ("GMAIL_CLIENT_ID", getattr(s, "gmail_client_id", "")),
        ("GMAIL_CLIENT_SECRET", getattr(s, "gmail_client_secret", "")),
        ("GMAIL_REFRESH_TOKEN", getattr(s, "gmail_refresh_token", "")),
        ("GMAIL_SENDER", getattr(s, "gmail_sender", "")),
    )
    return [name for name, value in checks if not (value or "").strip()]


def _google_oauth_values(s) -> dict[str, str]:
    """Réglages Google Sign-In, sans jamais exposer le client secret."""
    return {
        "GOOGLE_OAUTH_CLIENT_ID": (getattr(s, "google_oauth_client_id", "") or "").strip(),
        "GOOGLE_OAUTH_CLIENT_SECRET": (getattr(s, "google_oauth_client_secret", "") or "").strip(),
        "GOOGLE_OAUTH_REDIRECT_URI": (getattr(s, "google_oauth_redirect_uri", "") or "").strip(),
    }


def _missing_whatsapp_cloud_settings(s) -> list[str]:
    """Noms des réglages Cloud absents, jamais leurs valeurs."""
    checks = (
        ("META_WHATSAPP_ACCESS_TOKEN / WHATSAPP_ACCESS_TOKEN", getattr(s, "whatsapp_access_token", "")),
        ("META_WHATSAPP_PHONE_NUMBER_ID / WHATSAPP_PHONE_NUMBER_ID", getattr(s, "whatsapp_phone_number_id", "")),
        ("META_WHATSAPP_APP_SECRET / WHATSAPP_APP_SECRET", getattr(s, "whatsapp_app_secret", "")),
        ("META_WHATSAPP_VERIFY_TOKEN / WHATSAPP_VERIFY_TOKEN", getattr(s, "whatsapp_verify_token", "")),
    )
    return [name for name, value in checks if not (value or "").strip()]


def _log_whatsapp_configuration() -> None:
    """Trace la présence des réglages WhatsApp sans jamais révéler un secret."""
    s = get_settings()
    provider = (getattr(s, "whatsapp_provider", "") or "").strip().lower()

    def presence(value) -> str:
        return "set" if (value or "").strip() else "missing"

    logger.info(
        "WhatsApp configuration: provider=%s access_token=%s phone_number_id=%s "
        "app_secret=%s verify_token=%s business_account_id=%s api_version=%s",
        provider or "missing",
        presence(getattr(s, "whatsapp_access_token", "")),
        presence(getattr(s, "whatsapp_phone_number_id", "")),
        presence(getattr(s, "whatsapp_app_secret", "")),
        presence(getattr(s, "whatsapp_verify_token", "")),
        presence(getattr(s, "whatsapp_business_account_id", "")),
        (getattr(s, "whatsapp_api_version", "") or "missing"),
    )


def _log_assistant_configuration() -> None:
    """Trace l'état de l'assistant IA sans jamais révéler un secret.

    Un opérateur doit pouvoir vérifier en une ligne si le LLM conversationnel
    est réellement actif, ou si le bot répond uniquement avec le pipeline
    déterministe faute de clé ou de modèle autorisé.
    """
    from app.services.ai_gateway.registry import model_is_allowed

    s = get_settings()
    provider = (getattr(s, "conversation_planner_provider", "none") or "none").strip().lower()
    model = (getattr(s, "conversation_planner_model", "") or "").strip()
    key_present = bool((getattr(s, "rodium_api_key", "") or "").strip())
    allowed = model_is_allowed("rodium", model) if model else False
    active = provider in {"rodium", "auto"} and key_present and allowed
    logger.info(
        "Assistant LLM: provider=%s model=%s api_key=%s gateway_allowed=%s active=%s "
        "recaps=%s recap_hour=%s",
        provider,
        model or "missing",
        "set" if key_present else "missing",
        "yes" if allowed else "no",
        "yes" if active else "no",
        "on" if getattr(s, "whatsapp_recap_enabled", False) else "off",
        getattr(s, "whatsapp_recap_hour", "-"),
    )
    if provider in {"rodium", "auto"} and key_present and not allowed:
        logger.warning(
            "Assistant LLM désactivé par la passerelle : ajoutez "
            "rodium:%s à AI_GATEWAY_ALLOWED_MODELS.",
            model or "anthropic/claude-haiku-5-5",
        )


def validate_runtime_security(cfg=None) -> None:
    s = cfg or get_settings()
    env = (s.app_env or "").strip().lower()
    if env not in KNOWN_ENVS:
        raise RuntimeError(
            f"APP_ENV={s.app_env!r} is not recognized; use production, staging "
            "or development/local/test."
        )
    whatsapp_provider = (getattr(s, "whatsapp_provider", "") or "").strip().lower()
    if whatsapp_provider not in {"simulated", "cloud", "meta", "hybrid", "baileys"}:
        raise RuntimeError(
            "WHATSAPP_PROVIDER must be one of: simulated, cloud, meta, hybrid, baileys."
        )
    # Sérialisation conversationnelle en mémoire processus : un seul worker
    # est supporté. Tout dépassement explicite échoue au démarrage plutôt
    # que de dégrader silencieusement la cohérence des aperçus.
    _workers_raw = os.environ.get("WEB_CONCURRENCY") or os.environ.get("UVICORN_WORKERS") or "1"
    try:
        _workers = int(_workers_raw)
    except (TypeError, ValueError):
        raise RuntimeError(f"WEB_CONCURRENCY/UVICORN_WORKERS={_workers_raw!r} is not an integer.")
    if _workers != 1:
        raise RuntimeError(
            "This deployment requires exactly 1 worker (in-process conversation "
            "locks); multi-worker requires a distributed lock decision first."
        )
    restricted_env = env in PRODUCTION_ENVS or env in STAGING_ENVS
    # Autorisation explicite et réversible d'utiliser des fournisseurs simulés
    # en staging uniquement. Jamais en production, même si le drapeau est posé.
    simulated_providers_allowed = (
        env in STAGING_ENVS
        and bool(getattr(s, "allow_simulated_providers", False))
    )
    if restricted_env:
        # OTP : secret dédié, fort, distinct de AUTH_SECRET_KEY. Aucun repli
        # connu, y compris en staging/preprod.
        otp_secret = (getattr(s, "otp_hash_secret", "") or "").strip()
        auth_secret = (getattr(s, "auth_secret_key", "") or "").strip()
        weak_secrets = {
            "",
            "change-me",
            "change-me-in-production",
            "secret",
            "dev-secret",
            "your-secret-key",
            "otp-secret",
        }
        if (
            otp_secret in weak_secrets
            or len(otp_secret) < 32
            or hmac.compare_digest(otp_secret, auth_secret)
        ):
            raise RuntimeError(
                "OTP_HASH_SECRET must be a strong dedicated secret (>= 32 characters) "
                "distinct from AUTH_SECRET_KEY when APP_ENV is production or staging."
            )

        email_provider = (getattr(s, "email_provider", "") or "console").strip().lower()
        if email_provider == "console":
            if not simulated_providers_allowed:
                raise RuntimeError(
                    "EMAIL_PROVIDER=console is only allowed in staging when "
                    "ALLOW_SIMULATED_PROVIDERS=true; production never allows it."
                )
        elif email_provider not in {"smtp", "resend", "gmail"}:
            raise RuntimeError(
                "EMAIL_PROVIDER must be smtp, resend or gmail when APP_ENV is production or "
                "staging; console mode would log verification codes and links."
            )
        if email_provider == "resend":
            if not (getattr(s, "resend_api_key", "") or "").strip():
                raise RuntimeError("RESEND_API_KEY must be configured when EMAIL_PROVIDER=resend.")
            if not (getattr(s, "resend_from_email", "") or "").strip():
                raise RuntimeError("RESEND_FROM_EMAIL must be configured when EMAIL_PROVIDER=resend.")
        if email_provider == "gmail":
            missing = _missing_gmail_settings(s)
            if missing:
                raise RuntimeError(
                    f"{', '.join(missing)} must be configured when EMAIL_PROVIDER=gmail."
                )

        # Google Sign-In : fonctionnalité optionnelle, mais jamais à moitié
        # configurée en staging/production. Le callback doit être HTTPS.
        google_values = _google_oauth_values(s)
        if any(google_values.values()) and not all(google_values.values()):
            missing = [name for name, value in google_values.items() if not value]
            raise RuntimeError(
                f"{', '.join(missing)} must be configured together for Google sign-in."
            )
        if all(google_values.values()):
            if not google_values["GOOGLE_OAUTH_REDIRECT_URI"].lower().startswith("https://"):
                raise RuntimeError(
                    "GOOGLE_OAUTH_REDIRECT_URI must use HTTPS when APP_ENV is production or staging."
                )
            for name, attr in (
                ("GOOGLE_OAUTH_TOKEN_URL", "google_oauth_token_url"),
                ("GOOGLE_OAUTH_USERINFO_URL", "google_oauth_userinfo_url"),
            ):
                if not (getattr(s, attr, "") or "").strip().lower().startswith("https://"):
                    raise RuntimeError(f"{name} must use HTTPS.")
        if not restricted_env:
            pass

        # WhatsApp : jamais le simulateur en production. En staging, uniquement
        # avec l'autorisation explicite ALLOW_SIMULATED_PROVIDERS=true.
        if whatsapp_provider == "simulated" and not simulated_providers_allowed:
            raise RuntimeError(
                "WHATSAPP_PROVIDER=simulated is not allowed in production or staging "
                "unless ALLOW_SIMULATED_PROVIDERS=true is set explicitly in staging."
            )
        if whatsapp_provider in {"cloud", "meta", "hybrid"}:
            missing = _missing_whatsapp_cloud_settings(s)
            if missing:
                raise RuntimeError(
                    "WhatsApp Cloud API is selected but these settings are missing: "
                    + ", ".join(missing)
                    + "."
                )
            # En hybride avec gateway Baileys active, les codes OTP partent en
            # texte libre par la gateway : le template Meta n'est pas requis.
            baileys_otp = whatsapp_provider == "hybrid" and bool(
                getattr(s, "baileys_internal_enabled", False)
            )
            if not baileys_otp and not (
                getattr(s, "whatsapp_otp_template_name", "") or ""
            ).strip():
                raise RuntimeError(
                    "WHATSAPP_OTP_TEMPLATE_NAME must reference an approved Meta "
                    "authentication template when WHATSAPP_PROVIDER=cloud."
                )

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
    if not bool(getattr(s, "admin_mfa_required_in_production", True)):
        raise RuntimeError(
            "ADMIN_MFA_REQUIRED_IN_PRODUCTION must be true when APP_ENV is production."
        )
    proxy_secret = (getattr(s, "proxy_shared_secret", "") or "").strip()
    if len(proxy_secret) < 32:
        raise RuntimeError(
            "PROXY_SHARED_SECRET must be at least 32 characters in production: "
            "the API must only be reachable through the Cloudflare Pages proxy."
        )
    database_url = (getattr(s, "sqlalchemy_database_url", "") or "").strip()
    if database_url.startswith("postgresql"):
        query = parse_qs(database_url.split("?", 1)[1]) if "?" in database_url else {}
        sslmode = (query.get("sslmode") or [""])[0].strip().lower()
        if sslmode not in {"require", "verify-ca", "verify-full"} and "ssl" not in query:
            raise RuntimeError(
                "DATABASE_URL must require TLS (sslmode=require, verify-ca or "
                "verify-full) when APP_ENV is production."
            )
    email_provider = (getattr(s, "email_provider", "") or "console").lower()
    if email_provider not in {"smtp", "resend", "gmail"}:
        raise RuntimeError(
            "EMAIL_PROVIDER must be smtp, resend or gmail in production; console mode would log "
            "verification and password-reset links."
        )
    if email_provider == "resend":
        if not (getattr(s, "resend_api_key", "") or "").strip():
            raise RuntimeError("RESEND_API_KEY must be configured when EMAIL_PROVIDER=resend.")
        if not (getattr(s, "resend_from_email", "") or "").strip():
            raise RuntimeError("RESEND_FROM_EMAIL must be configured when EMAIL_PROVIDER=resend.")
        base_url = (getattr(s, "resend_api_base_url", "") or "").strip().lower()
        if not base_url.startswith("https://"):
            raise RuntimeError("RESEND_API_BASE_URL must use HTTPS.")
    if email_provider == "gmail":
        missing = _missing_gmail_settings(s)
        if missing:
            raise RuntimeError(
                f"{', '.join(missing)} must be configured when EMAIL_PROVIDER=gmail."
            )
        if "@" not in (getattr(s, "gmail_sender", "") or ""):
            raise RuntimeError("GMAIL_SENDER must be a valid email address.")
        token_url = (getattr(s, "gmail_token_url", "") or "").strip().lower()
        api_base = (getattr(s, "gmail_api_base_url", "") or "").strip().lower()
        if not token_url.startswith("https://") or not api_base.startswith("https://"):
            raise RuntimeError("GMAIL_TOKEN_URL and GMAIL_API_BASE_URL must use HTTPS.")
    smtp_from = (getattr(s, "smtp_from", "") or "").strip()
    smtp_host = (getattr(s, "smtp_host", "") or "").strip()
    if email_provider == "smtp" and (not smtp_host or not smtp_from):
        raise RuntimeError(
            "SMTP_HOST and SMTP_FROM must be configured when EMAIL_PROVIDER=smtp in production."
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
    if whatsapp_provider in {"meta", "cloud", "hybrid"}:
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
    if whatsapp_provider in {"baileys", "hybrid"}:
        if len((getattr(s, "baileys_internal_token", "") or "").strip()) < 32:
            raise RuntimeError(
                "BAILEYS_INTERNAL_TOKEN must be at least 32 characters in production "
                "when WHATSAPP_PROVIDER is baileys or hybrid."
            )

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

    if (getattr(s, "transcription_provider", "") or "").strip().lower() == "openai":
        transcription_key = (getattr(s, "transcription_api_key", "") or "").strip() or (
            getattr(s, "stt_api_key", "") or ""
        ).strip()
        if not transcription_key:
            raise RuntimeError(
                "TRANSCRIPTION_API_KEY must be configured when TRANSCRIPTION_PROVIDER=openai."
            )

    if (getattr(s, "transcription_provider", "") or "none").strip().lower() == "openai":
        transcription_key = (getattr(s, "transcription_api_key", "") or "").strip() or (
            getattr(s, "stt_api_key", "") or ""
        ).strip()
        if not transcription_key:
            raise RuntimeError(
                "TRANSCRIPTION_API_KEY must be configured when TRANSCRIPTION_PROVIDER=openai."
            )

    if (getattr(s, "transcription_provider", "") or "").strip().lower() == "groq":
        # Clé dédiée : ne jamais réutiliser une clé Rodium/OpenAI par défaut.
        if restricted_env and not (getattr(s, "groq_api_key", "") or "").strip():
            raise RuntimeError(
                "GROQ_API_KEY must be configured when TRANSCRIPTION_PROVIDER=groq."
            )

    # Secours STT opt-in : chaque fournisseur listé doit être réellement
    # constructible et autorisé, sinon le fallback serait une fausse garantie.
    _primary_stt = (getattr(s, "transcription_provider", "") or "none").strip().lower()
    _fallback_names: list[str] = []
    for _item in (getattr(s, "transcription_fallback_providers", "") or "").split(","):
        _name = _item.strip().lower()
        if _name not in {"rodium", "openai", "groq"} or _name == _primary_stt:
            continue
        if _name not in _fallback_names:
            _fallback_names.append(_name)
    _allowed_pairs = {
        item.strip()
        for item in (getattr(s, "ai_gateway_allowed_models", "") or "").split(",")
        if item.strip()
    }
    for _name in _fallback_names:
        if _name == "rodium":
            if restricted_env and not (getattr(s, "rodium_api_key", "") or "").strip():
                raise RuntimeError(
                    "RODIUM_API_KEY must be configured when it is a STT fallback."
                )
            _model = (getattr(s, "rodium_stt_model", "") or "").strip()
        elif _name == "openai":
            _key = (getattr(s, "transcription_api_key", "") or "").strip() or (
                getattr(s, "stt_api_key", "") or ""
            ).strip()
            if restricted_env and not _key:
                raise RuntimeError(
                    "TRANSCRIPTION_API_KEY must be configured when OpenAI is a STT fallback."
                )
            _model = (getattr(s, "transcription_model", "") or "").strip()
        else:
            if restricted_env and not (getattr(s, "groq_api_key", "") or "").strip():
                raise RuntimeError(
                    "GROQ_API_KEY must be configured when Groq is a STT fallback."
                )
            _model = (getattr(s, "groq_stt_model", "") or "").strip()
        _pair = f"{_name}:{_model}" if _model else ""
        if restricted_env:
            if not _pair:
                raise RuntimeError(
                    f"A STT model must be configured for the {_name} fallback."
                )
            if not _allowed_pairs or _pair not in _allowed_pairs:
                raise RuntimeError(
                    "AI_GATEWAY_ALLOWED_MODELS must include "
                    f"{_pair} for the STT fallback."
                )

    # STT : la passerelle refuse tout modèle absent de l'allowlist (fail-closed).
    # On signale les incohérences explicites (allowlist renseignée mais modèle
    # manquant) plutôt que de laisser l'utilisateur découvrir un 502 à l'usage.
    # Une allowlist vide n'est JAMAIS interprétée comme une autorisation : la
    # passerelle la refuse déjà à l'exécution (échec fermé). On ne la traite
    # donc pas comme une erreur de démarrage, afin de ne pas bloquer un
    # déploiement dont l'activation STT est volontairement désactivée.
    _tp = (getattr(s, "transcription_provider", "") or "none").strip().lower()
    if _tp in {"rodium", "openai", "groq"}:
        if _tp == "rodium":
            _stt_model = (getattr(s, "rodium_stt_model", "") or "").strip()
        elif _tp == "groq":
            _stt_model = (getattr(s, "groq_stt_model", "") or "").strip()
        else:
            _stt_model = (getattr(s, "transcription_model", "") or "").strip()
        _allowed = {
            item.strip()
            for item in (getattr(s, "ai_gateway_allowed_models", "") or "").split(",")
            if item.strip()
        }
        _key = f"{_tp}:{_stt_model}" if _stt_model else ""
        if restricted_env:
            if _tp == "groq":
                # Groq est opt-in : en environnement restreint, la paire doit
                # être explicitement présente, même si l'allowlist est vide.
                if not _key:
                    raise RuntimeError(
                        "GROQ_STT_MODEL must be configured when TRANSCRIPTION_PROVIDER=groq."
                    )
                if not _allowed or _key not in _allowed:
                    raise RuntimeError(
                        "AI_GATEWAY_ALLOWED_MODELS must include "
                        f"{_key} for transcription."
                    )
            # Incohérence explicite : l'opérateur a listé des modèles mais a
            # oublié celui de la transcription.
            elif _allowed and _key and _key not in _allowed:
                raise RuntimeError(
                    f"AI_GATEWAY_ALLOWED_MODELS must include {_key} for transcription."
                )
        elif _allowed and _key and _key not in _allowed:
            import logging as _logging

            _logging.getLogger("bizsense.startup").warning(
                "STT model %s is not in AI_GATEWAY_ALLOWED_MODELS; transcription will fail.",
                _key,
            )


app = FastAPI(title=settings.app_name, debug=settings.debug)


@app.middleware("http")
async def _maintenance_gate(request, call_next):
    """Applique réellement ``maintenance.enabled`` du Super Admin.

    La supervision, la santé, la page publique et le webhook Meta restent
    joignables : couper ces chemins empêcherait de diagnostiquer la panne ou
    de recevoir les messages. Le reste de l'API renvoie 503 sans divulguer de
    détail interne.
    """
    try:
        from app.services.platform_settings_service import maintenance_enabled

        enabled = maintenance_enabled()
    except Exception:  # pragma: no cover - la maintenance ne doit pas casser l'app
        enabled = False
    if not enabled or request.method == "OPTIONS":
        return await call_next(request)
    path = (request.url.path or "/").rstrip("/") or "/"
    if (
        path in {"/health", "/health/ready", "/privacy"}
        or path.startswith("/api/admin")
        or path in WHATSAPP_WEBHOOK_PATHS
        or path in BAILEYS_INTERNAL_PATHS
    ):
        return await call_next(request)
    return JSONResponse(
        status_code=503,
        content={"detail": "Service temporarily unavailable (maintenance)"},
        headers={"Retry-After": "300"},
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


# Chemins du gateway Baileys interne : authentifiés par leur jeton dédié
# (jamais le secret du proxy Cloudflare, dont la réutilisation est refusée
# par la route elle-même). Exactement les chemins montés par le routeur
# interne, rien d'autre.
BAILEYS_INTERNAL_PATHS = frozenset(
    {
        "/api/internal/whatsapp/turn",
        "/api/internal/whatsapp/audio-turn",
        "/api/internal/whatsapp/document-turn",
        "/api/internal/whatsapp/proactive-sweep",
    }
)


def _is_proxy_exempt_path(path: str, method: str) -> bool:
    """Chemins publics qui ne passent pas par le secret du proxy.

    Le webhook Meta est authentifié par HMAC, jamais par le secret Cloudflare :
    il doit rester joignable sur ses deux chemins, y compris pendant la
    migration. Un contrôle pur facilite les tests de non-régression.
    """
    normalized = (path or "/").rstrip("/") or "/"
    if method == "OPTIONS":
        return True
    if normalized in {"/health", "/health/ready", "/privacy"}:
        return True
    if normalized in BAILEYS_INTERNAL_PATHS:
        return True
    # Seuls les chemins réellement exposés par le routeur sont exemptés, via
    # une constante partagée avec les décorateurs de la route. L'ancien alias
    # /api/whatsapp/webhook n'existe plus : le garder en préfixe ouvrirait une
    # faille si une route /api/whatsapp/webhook-* était ajoutée.
    return normalized in WHATSAPP_WEBHOOK_PATHS


@app.middleware("http")
async def _require_trusted_proxy(request, call_next):
    """Refuse les appels directs au backend public en production.

    La Function Cloudflare Pages ajoute un secret partagé. Sans lui, un client
    pourrait appeler Render directement et fournir son propre
    ``X-Forwarded-For`` : uvicorn ferait confiance à cet en-tête et les
    limiteurs par IP deviendraient contournables. Le webhook Meta et les
    healthchecks restent accessibles, protégés respectivement par HMAC et par
    l'absence de données sensibles.
    """
    s = get_settings()
    if (s.app_env or "").strip().lower() not in PRODUCTION_ENVS:
        return await call_next(request)
    if _is_proxy_exempt_path(request.url.path, request.method):
        return await call_next(request)
    expected = (s.proxy_shared_secret or "").strip()
    provided = request.headers.get("x-bizsense-proxy-secret", "")
    if not expected or not provided or not hmac.compare_digest(provided, expected):
        return JSONResponse(status_code=403, content={"detail": "Forbidden"})
    return await call_next(request)


@app.middleware("http")
async def _hide_api_docs(request, call_next):
    """Swagger/ReDoc/OpenAPI ne sont pas exposés en production."""
    s = get_settings()
    if (s.app_env or "").strip().lower() in PRODUCTION_ENVS and request.url.path in {
        "/docs",
        "/redoc",
        "/openapi.json",
        "/docs/",
        "/redoc/",
    }:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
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
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    if request.url.path.startswith("/api") or request.url.path.startswith("/privacy"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Pragma", "no-cache")
    return response


# Ajouté après les middlewares ci-dessus : il enveloppe le limiteur de corps et
# le routeur, donc chaque réponse (y compris 413 et 404) porte un request ID.
install_observability(app)

# CORS en dernier pour être le plus externe : ses en-têtes s'appliquent aussi
# aux réponses d'erreur produites par les autres middlewares.
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_allowed_origins(settings),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "X-CSRF-Token",
        "X-BizSense-Session-Mode",
        "X-BizSense-Proxy-Secret",
    ],
    # Permet au frontend de lire l'identifiant de corrélation d'une erreur.
    expose_headers=["X-Request-ID", "X-Idempotent-Replay"],
)


app.include_router(health.router)
app.include_router(privacy.router)
app.include_router(auth.router)
app.include_router(business_team.router)
app.include_router(verification.router, prefix="/api/auth/verification")
app.include_router(verification.router, prefix="/auth/verification")
app.include_router(onboarding.router)
app.include_router(admin_auth.router)
app.include_router(admin_ai_analyses.router)
app.include_router(admin_dashboard.router)
app.include_router(admin_ai_usage.router)
app.include_router(admin_merchants.router)
app.include_router(admin_businesses.router)
app.include_router(admin_transactions.router)
app.include_router(admin_whatsapp.router)
app.include_router(admin_integrations.router)
app.include_router(admin_audit_logs.router)
app.include_router(admin_roles.router)
app.include_router(admin_settings.router)
app.include_router(admin_support.router)
app.include_router(admin_platform.router)
app.include_router(admin_superadmin.router)
app.include_router(ai_analyses.router)
app.include_router(audit.router)
app.include_router(financial_accounts.router)
app.include_router(customers.router)
app.include_router(receivables.router)
app.include_router(suppliers.router)
app.include_router(reconciliations.router)
app.include_router(reports.router)
app.include_router(intelligence.router, prefix="/api")
app.include_router(categories.router)
app.include_router(documents.router)
app.include_router(products.router)
app.include_router(sales.router)
app.include_router(simulate.router)
app.include_router(assistant_voice.router)
app.include_router(assistant_text.router)
app.include_router(conversations.router)
app.include_router(pending_confirmations.router)
app.include_router(transactions.router)
app.include_router(whatsapp_webhook.router)
app.include_router(whatsapp_status.router)
app.include_router(internal_whatsapp.router)


@app.on_event("startup")
def on_startup() -> None:
    # Uvicorn applique sa propre configuration de logging après l'import du
    # module : on réapplique le format JSON pour que les logs restent
    # exploitables en production.
    setup_logging(environment=settings.app_env, force=True)
    try:
        validate_runtime_security()
        _log_whatsapp_configuration()
        _log_assistant_configuration()
        init_db()
    except Exception as exc:  # noqa: BLE001 - expose the real startup failure
        logger.exception("STARTUP FAILED: %s: %s", type(exc).__name__, exc)
        raise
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
