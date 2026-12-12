import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "BizSense AI"
    app_env: str = "development"
    debug: bool = False
    # Autorisation explicite, uniquement en staging, d'utiliser des fournisseurs
    # simulés/console. Jamais en production. Désactivée par défaut.
    allow_simulated_providers: bool = False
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
    # WHATSAPP_BUSINESS_PHONE_NUMBER est l'alias officiel demandé ; le champ
    # historique whatsapp_display_phone_number reste supporté.
    whatsapp_business_phone_number: str = ""
    whatsapp_display_phone_number: str = ""
    whatsapp_business_account_id: str = ""
    whatsapp_graph_base_url: str = "https://graph.facebook.com"
    whatsapp_timeout_seconds: float = 15.0

    # Alias officiels de la mission Meta. Les noms WHATSAPP_* restent la
    # référence interne et sont conservés pour ne pas casser les déploiements
    # existants. Les valeurs META_* ne remplacent un champ que s'il est vide.
    meta_whatsapp_access_token: str = ""
    meta_whatsapp_phone_number_id: str = ""
    meta_whatsapp_business_account_id: str = ""
    meta_whatsapp_app_secret: str = ""
    meta_whatsapp_verify_token: str = ""
    meta_graph_api_version: str = ""

    # Retries sortants : uniquement 429/5xx et erreurs de connexion sûres.
    # Un timeout de lecture n'est jamais rejoué (le message a pu être accepté).
    whatsapp_max_attempts: int = 3
    whatsapp_retry_backoff_seconds: float = 0.5
    whatsapp_retry_max_backoff_seconds: float = 4.0
    # Fenêtre de service client Meta. Les réponses réactives sont dedans ; un
    # envoi proactif hors fenêtre doit passer par un template approuvé.
    whatsapp_customer_service_window_hours: int = 24
    # Limite locale de protection du webhook (par IP, par minute).
    whatsapp_webhook_rate_limit_per_minute: int = 600

    # Baileys internal gateway. Disabled by default; enabling it requires the
    # kill-switch above plus a dedicated token (48+ characters in production)
    # and only explicit per-number mappings there (no wildcard in production).
    baileys_internal_enabled: bool = False
    baileys_internal_token: str = ""
    baileys_gateway_url: str = ""
    baileys_demo_mappings_json: str = "{}"
    baileys_rate_limit_per_minute: int = 30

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

    # Modèle rapide RodiumAI : compréhension des messages (LLM).
    rodium_fast_model: str = "google/gemini-3.8-flash"
    # Modèle STT dédié via RodiumAI. Identifiant vérifié dans le catalogue public
    # le 2026-11-30. Ne pas utiliser le modèle de génération pour la transcription.
    rodium_stt_model: str = "google/gemini-3.5-transcribe"
    rodium_fast_timeout_seconds: float = 25.0
    rodium_fast_max_output_tokens: int = 4000
    # Mesuré sur gemini-3.8-flash : ~3 s au lieu de 5 à 23 s. Vide = non envoyé.
    rodium_fast_reasoning_effort: str = "low"

    # Reformulation IA des messages non compris par l'extracteur déterministe.
    message_understanding_provider: str = "none"  # none | rodium

    # Planificateur conversationnel central (Claude Haiku 5.5 via RodiumAI).
    # ``none`` (défaut) : activation explicite requise, pipeline déterministe seul.
    # ``rodium``/``auto`` activent le planificateur dès que RODIUM_API_KEY et le
    # modèle sont présents, sinon fallback déterministe ; aucune requête n'est
    # tentée sans clé. Le modèle doit en outre figurer dans
    # AI_GATEWAY_ALLOWED_MODELS, sinon la passerelle refuse l'appel (échec fermé)
    # et le déterministe reprend la main.
    conversation_planner_provider: str = "none"  # none | rodium | auto
    conversation_planner_model: str = "anthropic/claude-haiku-5-5"
    conversation_planner_timeout_seconds: float = 20.0
    conversation_planner_max_output_tokens: int = 1500
    conversation_planner_max_tool_calls: int = 4
    conversation_planner_min_confidence: float = 0.55
    conversation_planner_max_input_chars: int = 6000
    # Rédaction finale à partir des seuls résultats d'outils. Si désactivée,
    # un template déterministe est utilisé (aucun second appel LLM).
    conversation_composer_enabled: bool = True
    conversation_composer_timeout_seconds: float = 15.0
    conversation_composer_max_output_tokens: int = 1200
    conversation_composer_max_chars: int = 2000
    # Fenêtre d'historique conversationnel envoyée au planificateur.
    conversation_history_max_messages: int = 8

    # Relances proactives (bilan du jour, bilan de la semaine). Désactivées par
    # défaut : activation explicite requise. Le worker de notifications génère
    # au plus un récapitulatif par jour et par semaine et par commerce,
    # uniquement avec consentement WhatsApp explicite. Aucune écriture
    # financière n'est créée ; le texte vient des rapports backend.
    whatsapp_recap_enabled: bool = True
    # Heure locale du commerce à partir de laquelle le bilan du jour part.
    whatsapp_recap_hour: int = 18
    whatsapp_recap_weekly_enabled: bool = True
    # 0 = lundi. Le bilan de la semaine est envoyé ce jour-là dès l'heure ci-dessus.
    whatsapp_recap_weekly_weekday: int = 0
    # Borne de sécurité par lot du worker (aucun envoi en masse non borné).
    whatsapp_recap_max_businesses: int = 200
    # Fréquence de balayage des relances (secondes). Les envois eux-mêmes sont
    # dédupliqués en base : ce réglage ne fait que borner le coût de calcul.
    whatsapp_recap_sweep_seconds: int = 900

    # Sale comprehension (Task 8). "simulated" is deterministic and free (default).
    sale_extraction_provider: str = "simulated"  # simulated | rodium | openai | none
    sale_extraction_api_key: str = ""
    sale_extraction_api_url: str = "https://api.openai.com/v1/chat/completions"
    sale_extraction_model: str = "gpt-4o-mini"
    sale_extraction_timeout_seconds: float = 20.0

    # Passerelle IA centralisée. Liste blanche épinglée, séparée par des
    # virgules, au format ``provider_access:model``. Vide = aucun modèle
    # autorisé (échec fermé) : pour activer l'assistant Claude Haiku 5.5, il
    # faut y inscrire ``rodium:anthropic/claude-haiku-5-5``.
    ai_gateway_allowed_models: str = ""
    # 0 = aucune borne. Au-delà, une entrée trop volumineuse est refusée avant
    # tout appel réseau (aucun contenu n'est journalisé).
    ai_gateway_max_input_chars: int = 12000
    # Période calendaire des quotas : début de mois dans ce fuseau, converti en
    # UTC. Le plafond application est la ligne AIQuota(merchant_id="",
    # feature="__all__"), réservée par la passerelle en PLUS du quota
    # (marchand, fonctionnalité) avant tout appel réseau. Aucun réglage inactif.
    ai_quota_timezone: str = "UTC"
    # Plafond appliqué aux lignes de quota créées implicitement quand aucune
    # limite n'a été définie (ni reportée de la période précédente).
    # 0 = illimité : comportement historique, visible comme alerte côté admin
    # pour le plafond global ``__all__``. Valeur positive = plafond réel.
    ai_quota_default_limit: int = 0
    # Rétention des périodes de quota : 0 = tout conserver sans archivage.
    # Au-delà de ce nombre de mois, la maintenance admin marque les anciennes
    # périodes comme archivées (aucune ligne n'est jamais supprimée).
    ai_quota_retention_months: int = 0
    # Une réservation d'usage sans issue après ce délai est réconciliée en
    # ``unknown_after_call`` par la maintenance (quota conservé, aucun retry).
    ai_reservation_stale_minutes: int = 15
    # Timeout de connexion passerelle (valeur initiale de développement D11).
    # Le délai de lecture reste celui de la fonctionnalité (voir ci-dessous).
    ai_gateway_connect_timeout_seconds: float = 5.0
    # Timeouts par fonctionnalité (aucun timeout global de 30 s) :
    #   analyze_financial_snapshot -> rodium_timeout_seconds (90)
    #   understand_message / extract_sale -> rodium_fast_timeout_seconds (25)
    #   transcribe_audio -> transcription_timeout_seconds (60)

    stt_provider: str = "mock"
    stt_api_key: str = ""

    # Transcription vocale (Task 4)
    transcription_provider: str = "none"  # none | simulated | rodium | openai | groq
    # Secours opt-in, ordonné, séparé par des virgules : rodium | openai | groq.
    # Vide = aucun fallback (comportement historique). Chaque fournisseur est
    # essayé au plus une fois, et jamais après une erreur d'audio invalide ou
    # un quota épuisé.
    transcription_fallback_providers: str = ""
    # Texte renvoyé par le fournisseur `simulated` : permet aux tests E2E de
    # rejouer une phrase métier connue sans appeler de service externe.
    transcription_simulated_text: str = ""
    transcription_api_key: str = ""
    transcription_api_url: str = "https://api.openai.com/v1/audio/transcriptions"
    transcription_model: str = "openai/gpt-transcribe"
    transcription_max_bytes: int = 10 * 1024 * 1024  # 10 MB
    transcription_max_duration_seconds: int = 300  # 5 min
    # Délai d'une transcription, lu par la passerelle pour transcribe_audio et
    # passé explicitement aux deux branches du fournisseur de transcription.
    transcription_timeout_seconds: float = 60.0
    transcription_allowed_mime_types: str = "audio/ogg,audio/mpeg,audio/mp4,audio/wav,audio/webm,audio/m4a,audio/x-m4a"

    # Groq STT : fournisseur direct indépendant de Rodium/OpenAI. La clé est
    # dédiée : aucun repli vers RODIUM_API_KEY ou TRANSCRIPTION_API_KEY.
    groq_api_key: str = ""
    groq_api_url: str = "https://api.groq.com/openai/v1"
    groq_stt_model: str = "whisper-large-v3"

    # Synthèse vocale des réponses (TTS serveur, désactivé par défaut).
    # provider=none : aucun audio généré, les réponses restent textuelles.
    # openai/rodium : endpoint compatible /audio/speech ; un modèle
    # instructable (gpt-4o-mini-tts) reçoit les instructions d'accent.
    tts_provider: str = "none"  # none | openai | rodium | elevenlabs
    tts_api_key: str = ""
    tts_base_url: str = "https://api.openai.com/v1"
    tts_output_format: str = "opus"
    tts_model: str = "gpt-4o-mini-tts"
    tts_voice: str = "alloy"
    # ElevenLabs (optionnel) : voix possédée/prémade accessible via API.
    # Aucune voix de la Voice Library n'est garantie en Free ; la voix doit
    # être auditionnée pour la qualité de l'accent français visé.
    elevenlabs_api_key: str = ""
    elevenlabs_base_url: str = "https://api.elevenlabs.io"
    elevenlabs_voice_id: str = ""
    elevenlabs_model_id: str = "eleven_multilingual_v2"
    elevenlabs_output_format: str = "opus_48000_128"
    elevenlabs_stability: float | None = None
    elevenlabs_similarity_boost: float | None = None
    elevenlabs_style: float | None = None
    elevenlabs_speed: float | None = None
    tts_instructions: str = (
        "Parle en français clair avec un accent ouest-africain naturel (Togo), "
        "ton chaleureux et posé, comme un assistant de confiance pour un commerçant."
    )
    tts_max_chars: int = 1200
    tts_timeout_seconds: float = 60.0

    # Canal vocal web (POST /api/assistant/voice/turn).
    # Une clé d'idempotence est conservée le temps de couvrir les reprises
    # clientes (réseau instable) sans accumuler les clés indéfiniment.
    voice_turn_idempotency_retention_hours: int = 24
    # Durée pendant laquelle un tour en cours bloque un nouvel essai avec la
    # même clé. Au-delà, l'issue est considérée inconnue : aucun rejeu aveugle.
    voice_turn_idempotency_lock_seconds: int = 120

    # Auth (Task 2 - dashboard/API access)
    # Vide en développement : une valeur éphémère est générée au démarrage.
    # Obligatoire (32 caractères minimum) en production.
    auth_secret_key: str = ""
    auth_algorithm: str = "HS256"
    auth_access_token_expire_minutes: int = 60 * 24
    # Les sessions d'administration sont plus courtes que celles des
    # commerçants : le back-office donne accès à toutes les données.
    admin_access_token_expire_minutes: int = 8 * 60
    auth_login_max_attempts: int = 30
    auth_login_window_seconds: int = 300
    # En production, un compte plateforme sans MFA ne reçoit qu'un jeton
    # d'enrôlement restreint, jamais une session administrative complète.
    admin_mfa_required_in_production: bool = True
    admin_mfa_enrollment_ttl_minutes: int = 10
    admin_mfa_activation_ttl_minutes: int = 10
    verification_token_ttl_hours: int = 24
    password_reset_token_ttl_minutes: int = 30

    # Preuve de possession du numéro (Phase 2). Le code est délivré par WhatsApp
    # et n'est jamais stocké en clair. Les bornes sont aussi imposées par le
    # service et la base : aucune variable historique ne peut les affaiblir.
    phone_verification_code_ttl_minutes: int = 5
    phone_verification_max_attempts: int = 5
    phone_verification_resend_cooldown_seconds: int = 60
    phone_verification_max_per_hour: int = 5
    # Jamais activé par défaut. N'a d'effet qu'en développement local/test
    # explicitement acté ; ignoré en production, staging et preprod.
    phone_verification_expose_code: bool = False

    # OTP unifié (e-mail Resend + WhatsApp Meta). Durable PostgreSQL.
    # Code 6 chiffres, hash HMAC-SHA256 avec contexte + identifiant ; jamais en clair.
    # OTP_HASH_SECRET est obligatoire, fort et distinct de AUTH_SECRET_KEY en
    # production/staging. En local/test uniquement, AUTH_SECRET_KEY peut servir
    # de repli explicite ; aucune valeur par défaut connue n'est utilisée.
    otp_hash_secret: str = ""
    otp_ttl_seconds: int = 300  # plafond absolu 300 s
    otp_max_attempts: int = 5  # plafond absolu 5
    otp_resend_delay_seconds: int = 60  # plancher absolu 60 s
    otp_requests_per_hour_per_user: int = 5
    otp_requests_per_hour_per_destination: int = 5
    otp_requests_per_hour_per_ip: int = 20
    otp_confirm_attempts_per_hour_per_ip: int = 50
    otp_confirm_attempts_per_hour_per_destination: int = 50

    # Resend transactionnel OTP e-mail. Secrets backend uniquement.
    resend_api_key: str = ""  # RESEND_API_KEY ; jamais frontend
    resend_from_email: str = ""  # RESEND_FROM_EMAIL ; domaine d'envoi vérifié
    resend_reply_to: str = ""  # RESEND_REPLY_TO ; optionnel
    resend_api_base_url: str = "https://api.resend.com"
    resend_timeout_seconds: float = 10.0

    # Gmail API OAuth2 (HTTPS 443). Alternative à SMTP lorsque l'hébergeur
    # filtre les ports sortants. Le refresh token est un secret backend.
    gmail_client_id: str = ""  # GMAIL_CLIENT_ID
    gmail_client_secret: str = ""  # GMAIL_CLIENT_SECRET
    gmail_refresh_token: str = ""  # GMAIL_REFRESH_TOKEN
    gmail_sender: str = ""  # GMAIL_SENDER ; compte Gmail autorisé
    gmail_token_url: str = "https://oauth2.googleapis.com/token"
    gmail_api_base_url: str = "https://gmail.googleapis.com"
    gmail_timeout_seconds: float = 10.0

    # Google Sign-In OAuth2 (client Web). Distinct du client Gmail API :
    # le frontend redirige vers Google, le backend échange le code.
    google_oauth_client_id: str = ""  # GOOGLE_OAUTH_CLIENT_ID ; public
    google_oauth_client_secret: str = ""  # GOOGLE_OAUTH_CLIENT_SECRET ; backend
    google_oauth_redirect_uri: str = ""  # GOOGLE_OAUTH_REDIRECT_URI ; callback frontend
    google_oauth_token_url: str = "https://oauth2.googleapis.com/token"
    google_oauth_userinfo_url: str = "https://www.googleapis.com/oauth2/v3/userinfo"
    google_oauth_timeout_seconds: float = 10.0

    # WhatsApp OTP Meta Cloud. Template d'authentification approuvé requis.
    whatsapp_otp_template_name: str = ""  # WHATSAPP_OTP_TEMPLATE_NAME
    whatsapp_otp_template_language: str = "fr"  # WHATSAPP_OTP_TEMPLATE_LANGUAGE
    whatsapp_otp_template_button_index: int = 0

    # Email delivery. `console` only logs in development; production must use
    # `smtp`, `resend` or `gmail`.
    email_provider: str = "console"  # console | smtp | resend | gmail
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
    # Ligne d'assistance humaine, distincte du numéro WhatsApp du bot.
    # Vide par défaut : aucun numéro fictif n'est publié.
    support_phone: str = ""

    # Comma-separated list. Wildcards are refused by the CORS middleware configuration.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # Proxys autorisés à fournir X-Forwarded-For (IP ou CIDR, "*" = tous).
    # Doit correspondre au proxy réel de l'hébergeur : sinon tous les clients
    # partagent l'adresse du proxy et les limiteurs par IP deviennent globaux.
    forwarded_allow_ips: str = "127.0.0.1"
    # Secret partagé avec la Function Cloudflare Pages qui relaie l'API.
    # Obligatoire en production : il empêche l'appel direct du backend public
    # et rend inexploitable l'usurpation de X-Forwarded-For.
    proxy_shared_secret: str = ""

    @field_validator("otp_ttl_seconds", mode="before")
    @classmethod
    def _cap_otp_ttl(cls, value) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return 300
        return max(60, min(parsed, 300))

    @field_validator("otp_max_attempts", mode="before")
    @classmethod
    def _cap_otp_attempts(cls, value) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return 5
        return max(1, min(parsed, 5))

    @field_validator("otp_resend_delay_seconds", mode="before")
    @classmethod
    def _floor_otp_resend(cls, value) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return 60
        return max(60, parsed)

    @field_validator("phone_verification_code_ttl_minutes", mode="before")
    @classmethod
    def _cap_legacy_otp_ttl(cls, value) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return 5
        return max(1, min(parsed, 5))

    @field_validator("phone_verification_max_attempts", mode="before")
    @classmethod
    def _cap_legacy_otp_attempts(cls, value) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return 5
        return max(1, min(parsed, 5))

    @field_validator("phone_verification_resend_cooldown_seconds", mode="before")
    @classmethod
    def _floor_legacy_otp_resend(cls, value) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return 60
        return max(60, parsed)

    @field_validator(
        "resend_timeout_seconds",
        "whatsapp_timeout_seconds",
        "smtp_timeout_seconds",
        "gmail_timeout_seconds",
        "google_oauth_timeout_seconds",
        mode="before",
    )
    @classmethod
    def _require_positive_timeout(cls, value) -> float:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return 10.0
        return parsed if parsed > 0 else 10.0

    @field_validator(
        "otp_requests_per_hour_per_user",
        "otp_requests_per_hour_per_destination",
        "otp_requests_per_hour_per_ip",
        "otp_confirm_attempts_per_hour_per_ip",
        "otp_confirm_attempts_per_hour_per_destination",
        "phone_verification_max_per_hour",
        mode="before",
    )
    @classmethod
    def _require_positive_rate_limit(cls, value) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return 1
        return max(1, parsed)

    @model_validator(mode="after")
    def _apply_meta_whatsapp_aliases(self) -> "Settings":
        aliases = {
            "whatsapp_access_token": self.meta_whatsapp_access_token,
            "whatsapp_phone_number_id": self.meta_whatsapp_phone_number_id,
            "whatsapp_business_account_id": self.meta_whatsapp_business_account_id,
            "whatsapp_app_secret": self.meta_whatsapp_app_secret,
            "whatsapp_verify_token": self.meta_whatsapp_verify_token,
            "whatsapp_api_version": self.meta_graph_api_version,
        }
        for field, alias_value in aliases.items():
            current = (getattr(self, field) or "").strip()
            replacement = (alias_value or "").strip()
            if not current and replacement:
                setattr(self, field, replacement)
        return self

    @property
    def whatsapp_cloud_configured(self) -> bool:
        """Présence des trois secrets indispensables, sans exposer leurs valeurs."""
        return bool(
            (self.whatsapp_access_token or "").strip()
            and (self.whatsapp_phone_number_id or "").strip()
            and (self.whatsapp_app_secret or "").strip()
        )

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


def load_settings() -> Settings:
    """Relit la configuration à chaque appel, sans passer par le cache.

    Réservé aux réglages qui doivent pouvoir être activés sans redémarrer le
    processus (connexion Google). Le reste de l'application utilise
    ``get_settings()`` pour conserver une configuration stable et cohérente.
    """
    return Settings()
