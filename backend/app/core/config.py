import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "BizSense AI"
    app_env: str = "development"
    debug: bool = True
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    database_url: str = "sqlite:///./data/bizsense.db"
    # Taille maximale d’un corps HTTP, vérifiée avant appel backend.
    max_request_body_bytes: int = 10_000_000
    # Migrations au démarrage. À laisser à true en développement ; en
    # production, `scripts/migrate.py` s'exécute avant le déploiement pour
    # éviter que plusieurs instances migrent en parallèle.
    db_auto_migrate: bool = True
    # Pool SQLAlchemy (PostgreSQL uniquement). Modeste par défaut : le pool de
    # Neon (PgBouncer) et les offres managées limitent les connexions.
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_pool_recycle_seconds: int = 300
    db_pool_timeout_seconds: int = 30
    default_timezone: str = "Africa/Lome"
    default_currency: str = "XOF"
    confirmation_expiry_minutes: int = 30

    whatsapp_provider: str = "simulated"
    # Vide en développement : une valeur éphémère est générée au démarrage.
    # Obligatoire (non faible) en production lorsque WHATSAPP_PROVIDER=cloud.
    whatsapp_verify_token: str = ""
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""
    # v21.0 cesse d'être servie par Meta le 21/01/2027.
    whatsapp_api_version: str = "v26.0"
    # Numéro Business affichable (chiffres), pour construire le lien wa.me.
    whatsapp_display_phone_number: str = ""
    whatsapp_graph_base_url: str = "https://graph.facebook.com"
    whatsapp_timeout_seconds: float = 15.0

    # Legacy AI flag (Phase 4). Kept for compatibility; it is not used by the
    # dedicated financial-analysis provider below.
    ai_provider: str = "mock"

    # Financial analysis provider (P0-B). Separate from AI_PROVIDER and from
    # the sale-extraction settings. RODIUM_API_KEY/RODIUM_API_URL are shared
    # names with the legacy RodiumAI configuration, but only this provider is
    # wired to the financial-analysis layer.
    financial_analysis_provider: str = "none"  # none | rodium
    rodium_api_key: str = ""
    rodium_api_url: str = "https://api.rodiumai.io/v1"
    rodium_model: str = ""
    # Modèles de secours pour l'analyse, séparés par des virgules.
    rodium_fallback_models: str = ""
    # Les modèles à raisonnement décomptent leur réflexion de ce plafond.
    rodium_timeout_seconds: float = 90.0
    rodium_max_output_tokens: int = 6000
    rodium_json_mode: bool = True
    rodium_token_parameter: str = "max_tokens"  # max_tokens | max_completion_tokens

    # Modèle rapide RodiumAI : compréhension des messages et transcription.
    rodium_fast_model: str = "google/gemini-3.8-flash"
    rodium_fast_timeout_seconds: float = 25.0
    rodium_fast_max_output_tokens: int = 4000
    # Mesuré sur gemini-3.8-flash : ~3 s au lieu de 5 à 23 s. Vide = non envoyé.
    rodium_fast_reasoning_effort: str = "low"

    # Reformulation IA des messages non compris par l'extracteur déterministe.
    message_understanding_provider: str = "none"  # none | rodium

    # Sale comprehension (Task 8). "simulated" is deterministic and free (default).
    sale_extraction_provider: str = "simulated"  # simulated | rodium | openai | none
    sale_extraction_api_key: str = ""
    sale_extraction_api_url: str = "https://api.openai.com/v1/chat/completions"
    sale_extraction_model: str = "gpt-4o-mini"
    sale_extraction_timeout_seconds: float = 20.0

    stt_provider: str = "mock"
    stt_api_key: str = ""

    # Transcription vocale (Task 4)
    transcription_provider: str = "none"  # none | simulated | rodium | openai
    transcription_api_key: str = ""
    transcription_api_url: str = "https://api.openai.com/v1/audio/transcriptions"
    transcription_model: str = "gpt-4o-mini-transcribe"
    transcription_max_bytes: int = 10 * 1024 * 1024  # 10 MB
    transcription_max_duration_seconds: int = 300  # 5 min
    transcription_allowed_mime_types: str = "audio/ogg,audio/mpeg,audio/mp4,audio/wav,audio/webm,audio/m4a,audio/x-m4a"

    # Auth (Task 2 - dashboard/API access)
    # Vide en développement : une valeur éphémère est générée au démarrage.
    # Obligatoire (32 caractères minimum) en production.
    auth_secret_key: str = ""
    auth_algorithm: str = "HS256"
    auth_access_token_expire_minutes: int = 60 * 24
    auth_login_max_attempts: int = 30
    auth_login_window_seconds: int = 300
    verification_token_ttl_hours: int = 24
    password_reset_token_ttl_minutes: int = 30

    # Preuve de possession du numéro (Phase 2). Le code est délivré par WhatsApp
    # et n'est jamais stocké en clair.
    phone_verification_code_ttl_minutes: int = 10
    phone_verification_max_attempts: int = 5
    phone_verification_resend_cooldown_seconds: int = 60
    phone_verification_max_per_hour: int = 5
    # Jamais activé par défaut. N'a d'effet qu'en développement local/test
    # explicitement acté ; ignoré en production, staging et preprod.
    phone_verification_expose_code: bool = False

    # Email delivery. `console` only logs in development; production must use `smtp`.
    email_provider: str = "console"  # console | smtp
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "BizSense AI <no-reply@bizsense.local>"
    smtp_starttls: bool = True
    smtp_ssl: bool = False
    smtp_timeout_seconds: float = 10.0
    frontend_app_url: str = "http://localhost:5173"
    # Affiché publiquement sur /privacy (URL exigée par Meta).
    privacy_contact_email: str = ""

    # Comma-separated list. Wildcards are refused by the CORS middleware configuration.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # Proxys autorisés à fournir X-Forwarded-For (IP ou CIDR, "*" = tous).
    # Doit correspondre au proxy réel de l'hébergeur : sinon tous les clients
    # partagent l'adresse du proxy et les limiteurs par IP deviennent globaux.
    forwarded_allow_ips: str = "127.0.0.1"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip() and origin.strip() != "*"]

    @property
    def sqlalchemy_database_url(self) -> str:
        url = self.database_url
        if url.startswith("sqlite:///"):
            sqlite_path = url.removeprefix("sqlite:///")
            if sqlite_path.startswith("./"):
                # Resolve relative sqlite paths from the backend directory.
                backend_dir = Path(__file__).resolve().parents[2]
                resolved = (backend_dir / sqlite_path[2:]).resolve()
                resolved.parent.mkdir(parents=True, exist_ok=True)
                return f"sqlite:///{resolved}"
            Path(sqlite_path).parent.mkdir(parents=True, exist_ok=True)
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url.removeprefix("postgres://")
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url.removeprefix("postgresql://")
        return url


PRODUCTION_ENVS = frozenset({"prod", "production"})
STAGING_ENVS = frozenset({"staging", "stage", "preprod", "pre-production"})
LOCAL_ENVS = frozenset({"dev", "development", "local", "test", "testing"})
KNOWN_ENVS = PRODUCTION_ENVS | STAGING_ENVS | LOCAL_ENVS


def phone_code_exposure_allowed(settings: Settings) -> bool:
    """Un code de vérification ne s'affiche que sur demande explicite, hors prod.

    Le drapeau seul ne suffit pas : production, staging et preprod n'exposent
    jamais le code, même si PHONE_VERIFICATION_EXPOSE_CODE=true.
    """
    env = (settings.app_env or "").strip().lower()
    if env not in LOCAL_ENVS:
        return False
    return bool(settings.phone_verification_expose_code)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if (settings.app_env or "").strip().lower() not in {"prod", "production"}:
        # Aucun secret par défaut partagé en développement : on génère une
        # valeur éphémère propre au processus. En production, une valeur vide
        # reste vide et validate_runtime_security() refuse le démarrage.
        if not (settings.auth_secret_key or "").strip():
            settings.auth_secret_key = secrets.token_urlsafe(32)
        if not (settings.whatsapp_verify_token or "").strip():
            settings.whatsapp_verify_token = secrets.token_urlsafe(32)
    return settings
