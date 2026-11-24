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
    default_timezone: str = "Africa/Lome"
    default_currency: str = "XOF"
    confirmation_expiry_minutes: int = 30

    whatsapp_provider: str = "simulated"
    whatsapp_verify_token: str = "change-me"
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_api_version: str = "v21.0"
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
    rodium_timeout_seconds: float = 30.0
    rodium_max_output_tokens: int = 1200
    rodium_json_mode: bool = True
    rodium_token_parameter: str = "max_tokens"  # max_tokens | max_completion_tokens

    # Sale comprehension (Task 8). "simulated" is deterministic and free (default).
    sale_extraction_provider: str = "simulated"  # simulated | openai | none
    sale_extraction_api_key: str = ""
    sale_extraction_api_url: str = "https://api.openai.com/v1/chat/completions"
    sale_extraction_model: str = "gpt-4o-mini"
    sale_extraction_timeout_seconds: float = 20.0

    stt_provider: str = "mock"
    stt_api_key: str = ""

    # Transcription vocale (Task 4)
    transcription_provider: str = "none"  # none | simulated | openai
    transcription_api_key: str = ""
    transcription_api_url: str = "https://api.openai.com/v1/audio/transcriptions"
    transcription_model: str = "gpt-4o-mini-transcribe"
    transcription_max_bytes: int = 10 * 1024 * 1024  # 10 MB
    transcription_max_duration_seconds: int = 300  # 5 min
    transcription_allowed_mime_types: str = "audio/ogg,audio/mpeg,audio/mp4,audio/wav,audio/webm,audio/m4a,audio/x-m4a"

    # Auth (Task 2 - dashboard/API access)
    auth_secret_key: str = "change-me-in-production"
    auth_algorithm: str = "HS256"
    auth_access_token_expire_minutes: int = 60 * 24
    auth_login_max_attempts: int = 30
    auth_login_window_seconds: int = 300
    verification_token_ttl_hours: int = 24
    password_reset_token_ttl_minutes: int = 30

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

    # Comma-separated list. Wildcards are refused by the CORS middleware configuration.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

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


@lru_cache
def get_settings() -> Settings:
    return Settings()
