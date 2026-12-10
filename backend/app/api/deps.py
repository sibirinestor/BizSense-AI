import os
from collections.abc import Generator

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.ai.sale_extraction import (
    SaleExtractionProvider,
    SimulatedSaleExtractionProvider,
    build_sale_extraction_provider,
)
from app.core.config import PRODUCTION_ENVS, get_settings
from app.core.rbac import Permission, has_permission
from app.core.security import (
    AuthError,
    decode_access_token,
    decode_admin_access_token,
    password_fingerprint,
)
from app.core.session_cookies import (
    ADMIN_SESSION_COOKIE,
    SESSION_COOKIE,
    SAFE_METHODS,
    csrf_is_valid,
)
from app.db.session import SessionLocal
from app.integrations.whatsapp_cloud import WhatsAppCloudProvider
from app.messaging.baileys import BaileysGatewayProvider
from app.messaging.base import MessagingProvider
from app.messaging.hybrid import HybridBaileysCloudProvider
from app.messaging.simulated import SimulatedWhatsAppProvider
from app.models.enums import UserRole
from app.models.merchant import User
from app.services.admin_permission_service import has_admin_permission
from app.services.audit_service import record_audit
from app.services.ai_gateway.contracts import FEATURE_TRANSCRIBE_AUDIO
from app.services.ai_gateway.gateway import feature_timeout
from app.services.financial_analysis_provider import FinancialAnalysisProvider
from app.services.financial_analysis_provider_factory import build_financial_analysis_provider
from app.services.phone_verification_service import has_proven_phone
from app.transcription.base import AudioTranscriptionProvider
from app.transcription.fallback import FallbackTranscriptionProvider
from app.transcription.openai_whisper import OpenAITranscriptionProvider
from app.transcription.simulated import SimulatedTranscriptionProvider


_simulated_provider = SimulatedWhatsAppProvider()
_simulated_transcription_provider = SimulatedTranscriptionProvider(
    text=get_settings().transcription_simulated_text or None
)
_simulated_sale_extraction_provider = SimulatedSaleExtractionProvider()
_bearer_scheme = HTTPBearer(auto_error=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _build_cloud_messaging_provider(settings) -> MessagingProvider:
    if not settings.whatsapp_access_token or not settings.whatsapp_phone_number_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="WhatsApp delivery is not configured.",
        )
    return WhatsAppCloudProvider(
        access_token=settings.whatsapp_access_token,
        phone_number_id=settings.whatsapp_phone_number_id,
        api_version=settings.whatsapp_api_version,
        base_url=settings.whatsapp_graph_base_url,
        timeout_seconds=float(settings.whatsapp_timeout_seconds),
        max_attempts=int(getattr(settings, "whatsapp_max_attempts", 3)),
        retry_backoff_seconds=float(
            getattr(settings, "whatsapp_retry_backoff_seconds", 0.5)
        ),
        retry_max_backoff_seconds=float(
            getattr(settings, "whatsapp_retry_max_backoff_seconds", 4.0)
        ),
    )


def get_messaging_provider() -> MessagingProvider:
    """Canal d'envoi : Cloud API, ou gateway Baileys proactif si configuré."""
    settings = get_settings()
    provider_name = (settings.whatsapp_provider or "").strip().lower()
    if provider_name == "hybrid":
        # Coexistence Baileys + Cloud : textes collectés pour la gateway,
        # interactifs envoyés par l'API Meta (voir messaging/hybrid.py).
        if settings.whatsapp_access_token and settings.whatsapp_phone_number_id:
            return HybridBaileysCloudProvider(_build_cloud_messaging_provider(settings))
        return _simulated_provider
    if provider_name in {"cloud", "meta"}:
        return _build_cloud_messaging_provider(settings)
    if provider_name == "baileys":
        gateway_url = os.environ.get("BAILEYS_GATEWAY_URL", "").strip()
        gateway_token = (settings.baileys_internal_token or "").strip()
        if gateway_url and gateway_token:
            return BaileysGatewayProvider(base_url=gateway_url, token=gateway_token)
        # Sans gateway joignable configuré, jamais d'envoi inventé : simulé.
        return _simulated_provider
    return _simulated_provider


def get_phone_verification_provider() -> MessagingProvider:
    """Canal d'envoi des codes de preuve de numéro.

    Gateway Baileys quand elle est configurée (le bot connecté envoie le code
    en texte, sans template Meta) ; Cloud API sinon ; simulateur en local.
    """
    settings = get_settings()
    gateway_url = (
        getattr(settings, "baileys_gateway_url", "") or os.environ.get("BAILEYS_GATEWAY_URL", "")
    ).strip()
    if (
        getattr(settings, "baileys_internal_enabled", False)
        and gateway_url
        and (getattr(settings, "baileys_internal_token", "") or "").strip()
    ):
        return BaileysGatewayProvider(
            base_url=gateway_url, token=settings.baileys_internal_token
        )
    if (settings.whatsapp_provider or "").strip().lower() in {"cloud", "meta"}:
        return _build_cloud_messaging_provider(settings)
    return _simulated_provider


def get_financial_analysis_provider() -> FinancialAnalysisProvider | None:
    """Provider d'analyse injecté dans le pipeline conversationnel."""
    settings = get_settings()
    if (settings.financial_analysis_provider or "none").strip().lower() in {"", "none"}:
        return None
    return build_financial_analysis_provider(settings)


def _cookie_authenticated_request(request: Request, *, admin: bool) -> bool:
    """Vérifie la protection CSRF uniquement pour une session par cookie."""
    if request.method in SAFE_METHODS:
        return True
    if not csrf_is_valid(request, admin=admin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing or invalid",
        )
    return True


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    cookie_token = request.cookies.get(SESSION_COOKIE)
    token = credentials.credentials if credentials and credentials.credentials else cookie_token
    used_cookie = not (credentials and credentials.credentials) and bool(cookie_token)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if used_cookie:
        _cookie_authenticated_request(request, admin=False)
    try:
        payload = decode_access_token(token)
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = payload.get("sub")
    user = db.get(User, user_id) if isinstance(user_id, str) else None
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # Les nouveaux jetons portent l'empreinte du mot de passe : un reset les
    # révoque immédiatement. Les anciens jetons sans empreinte restent acceptés
    # jusqu'à leur expiration.
    token_pwd = payload.get("pwd")
    if token_pwd is not None and token_pwd != password_fingerprint(user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # Jetons anciens sans `ver` restent valides uniquement si version courante 0.
    token_version = payload.get("ver", 0)
    if (
        not isinstance(token_version, int)
        or isinstance(token_version, bool)
        or token_version != user.auth_token_version
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")
    return current_user


def get_current_verified_user(current_user: User = Depends(get_current_active_user)) -> User:
    # Deux preuves acceptées : e-mail vérifié, ou numéro prouvé sur ce numéro
    # précis via WhatsApp. Un numéro simplement déclaré ne suffit jamais.
    if not current_user.is_verified and not has_proven_phone(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account verification required",
        )
    return current_user


def get_current_admin_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authentifie un token `admin_access` ou le cookie de session admin."""
    cookie_token = request.cookies.get(ADMIN_SESSION_COOKIE)
    token = credentials.credentials if credentials and credentials.credentials else cookie_token
    used_cookie = not (credentials and credentials.credentials) and bool(cookie_token)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if used_cookie:
        _cookie_authenticated_request(request, admin=True)
    try:
        payload = decode_admin_access_token(token)
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = payload.get("sub")
    user = db.get(User, user_id) if isinstance(user_id, str) else None
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    role = user.role.value if isinstance(user.role, UserRole) else str(user.role)
    if role == UserRole.MERCHANT_OWNER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Merchant account cannot access administration",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")
    settings = get_settings()
    if (
        (settings.app_env or "").strip().lower() in PRODUCTION_ENVS
        and bool(getattr(settings, "admin_mfa_required_in_production", True))
        and not getattr(user, "mfa_enabled", False)
    ):
        # Une session antérieure à l'application de la politique ne doit pas
        # contourner l'obligation MFA : elle est refusée jusqu'à l'enrôlement.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative MFA enrollment required",
        )
    if payload["ver"] != user.admin_token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrative session revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token_pwd = payload.get("pwd")
    if token_pwd is not None and token_pwd != password_fingerprint(user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_admin_permission(permission: Permission):
    """Dependency factory for `/api/admin/*` endpoints."""

    def _check(
        request: Request,
        current_user: User = Depends(get_current_admin_user),
        db: Session = Depends(get_db),
    ) -> User:
        if not has_admin_permission(db, current_user, permission):
            try:
                record_audit(
                    db,
                    action="admin.rbac.denied",
                    resource_type="admin_endpoint",
                    resource_id=permission.value,
                    actor=current_user,
                    request=request,
                    status="denied",
                    metadata={
                        "permission": permission.value,
                        "method": request.method,
                        "path": request.url.path,
                    },
                )
                db.commit()
            except Exception:
                db.rollback()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permission denied",
            )
        return current_user

    return _check


def require_admin_any_permission(permissions):
    """Comme `require_admin_permission`, mais accepte l'une des permissions.

    Usage Lot F (tickets support) : `admin:support:manage` (rôle SUPPORT)
    ou `admin:user:write` (rôle ADMIN) — alignement additif, aucun rôle ne
    perd un droit existant. L'audit de refus reste `admin.rbac.denied`.
    """
    permissions = tuple(permissions)

    def _check(
        request: Request,
        current_user: User = Depends(get_current_admin_user),
        db: Session = Depends(get_db),
    ) -> User:
        if not any(has_admin_permission(db, current_user, p) for p in permissions):
            try:
                record_audit(
                    db,
                    action="admin.rbac.denied",
                    resource_type="admin_endpoint",
                    resource_id="|".join(p.value for p in permissions),
                    actor=current_user,
                    request=request,
                    status="denied",
                    metadata={
                        "permissions": [p.value for p in permissions],
                        "method": request.method,
                        "path": request.url.path,
                    },
                )
                db.commit()
            except Exception:
                db.rollback()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permission denied",
            )
        return current_user

    return _check


def require_permission(permission: Permission):
    """Dependency factory enforcing the backend permission matrix."""

    def _check(current_user: User = Depends(get_current_verified_user)) -> User:
        if not has_permission(current_user.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permission denied",
            )
        return current_user

    return _check


def get_sale_extraction_provider() -> SaleExtractionProvider | None:
    settings = get_settings()
    provider = (settings.sale_extraction_provider or "none").lower().strip()
    if provider == "simulated":
        return _simulated_sale_extraction_provider
    if provider == "rodium":
        return build_sale_extraction_provider(
            provider=provider,
            api_key=settings.rodium_api_key.strip(),
            api_url=f"{settings.rodium_api_url.rstrip('/')}/chat/completions",
            model=settings.rodium_fast_model,
            timeout_seconds=settings.rodium_fast_timeout_seconds,
            max_output_tokens=settings.rodium_fast_max_output_tokens,
            reasoning_effort=settings.rodium_fast_reasoning_effort.strip(),
        )
    return build_sale_extraction_provider(
        provider=provider,
        api_key=settings.sale_extraction_api_key,
        api_url=settings.sale_extraction_api_url,
        model=settings.sale_extraction_model,
        timeout_seconds=float(settings.sale_extraction_timeout_seconds or 20.0),
    )


def _transcription_timeout(settings) -> float:
    configured_timeout = getattr(settings, "transcription_timeout_seconds", None)
    return float(
        configured_timeout
        if configured_timeout is not None
        else feature_timeout(FEATURE_TRANSCRIBE_AUDIO)
    )


def _build_transcription_provider(
    provider: str, settings, *, timeout_seconds: float
) -> AudioTranscriptionProvider | None:
    if provider in {"", "none", "disabled"}:
        return None
    if provider == "simulated":
        return _simulated_transcription_provider
    if provider == "rodium":
        rodium_key = (settings.rodium_api_key or "").strip()
        if not rodium_key:
            return None
        rodium_stt_model = (getattr(settings, "rodium_stt_model", "") or "").strip()
        if not rodium_stt_model:
            # Pas de repli silencieux vers un modèle conversationnel : la
            # transcription Rodium est indisponible tant qu'un modèle STT
            # vérifié n'est pas configuré.
            return None
        return OpenAITranscriptionProvider(
            api_key=rodium_key,
            api_url=f"{settings.rodium_api_url.rstrip('/')}/audio/transcriptions",
            model=rodium_stt_model,
            timeout_seconds=timeout_seconds,
            name="rodium",
        )
    if provider == "openai":
        api_key = (settings.transcription_api_key or "").strip() or (
            settings.stt_api_key or ""
        ).strip()
        if not api_key:
            # Ne pas faire échouer chaque webhook avec un 500 : le pipeline
            # répond que la transcription est indisponible et n'écrit rien.
            return None
        return OpenAITranscriptionProvider(
            api_key=api_key,
            api_url=settings.transcription_api_url,
            model=settings.transcription_model,
            timeout_seconds=timeout_seconds,
        )
    if provider == "groq":
        # Clé et modèle dédiés : aucun repli implicite vers Rodium ou OpenAI.
        # Le modèle Groq est déjà nu ; l'adaptateur ne doit ni ajouter ni
        # retirer de préfixe pour ce fournisseur.
        groq_key = (getattr(settings, "groq_api_key", "") or "").strip()
        if not groq_key:
            return None
        groq_stt_model = (getattr(settings, "groq_stt_model", "") or "").strip()
        if not groq_stt_model:
            return None
        groq_api_url = (getattr(settings, "groq_api_url", "") or "").strip()
        if not groq_api_url:
            return None
        return OpenAITranscriptionProvider(
            api_key=groq_key,
            api_url=f"{groq_api_url.rstrip('/')}/audio/transcriptions",
            model=groq_stt_model,
            timeout_seconds=timeout_seconds,
            name="groq",
        )
    return None


def transcription_fallback_names(settings, primary: str | None = None) -> list[str]:
    """Liste ordonnée des secours STT explicitement configurés.

    Valeurs acceptées : ``rodium``, ``openai``, ``groq``. Les doublons, le
    fournisseur principal et ``simulated`` sont ignorés : un simulateur ne doit
    jamais masquer une panne de production avec une transcription factice.
    """
    raw = (getattr(settings, "transcription_fallback_providers", "") or "").strip()
    names: list[str] = []
    for item in raw.split(","):
        name = item.strip().lower()
        if name not in {"rodium", "openai", "groq"}:
            continue
        if primary and name == primary:
            continue
        if name not in names:
            names.append(name)
    return names


def get_transcription_provider() -> AudioTranscriptionProvider | None:
    settings = get_settings()
    provider = (settings.transcription_provider or "none").lower().strip()
    transcription_timeout = _transcription_timeout(settings)
    primary = _build_transcription_provider(
        provider, settings, timeout_seconds=transcription_timeout
    )
    if primary is None:
        return None
    # Un fournisseur simulé ne participe jamais à une chaîne de secours.
    if provider not in {"rodium", "openai", "groq"}:
        return primary

    fallbacks = [
        built
        for name in transcription_fallback_names(settings, provider)
        if (built := _build_transcription_provider(
            name, settings, timeout_seconds=transcription_timeout
        ))
        is not None
    ]
    if not fallbacks:
        return primary
    return FallbackTranscriptionProvider([primary, *fallbacks])
