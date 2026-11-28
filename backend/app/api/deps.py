from collections.abc import Generator

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.ai.sale_extraction import (
    SaleExtractionProvider,
    SimulatedSaleExtractionProvider,
    build_sale_extraction_provider,
)
from app.core.config import get_settings
from app.core.rbac import Permission, has_permission
from app.core.security import (
    AuthError,
    decode_access_token,
    decode_admin_access_token,
    password_fingerprint,
)
from app.db.session import SessionLocal
from app.integrations.whatsapp_cloud import WhatsAppCloudProvider
from app.messaging.base import MessagingProvider
from app.messaging.simulated import SimulatedWhatsAppProvider
from app.models.enums import UserRole
from app.models.merchant import User
from app.services.admin_permission_service import has_admin_permission
from app.services.audit_service import record_audit
from app.services.phone_verification_service import has_proven_phone
from app.transcription.base import AudioTranscriptionProvider
from app.transcription.openai_whisper import OpenAITranscriptionProvider
from app.transcription.simulated import SimulatedTranscriptionProvider


_simulated_provider = SimulatedWhatsAppProvider()
_simulated_transcription_provider = SimulatedTranscriptionProvider()
_simulated_sale_extraction_provider = SimulatedSaleExtractionProvider()
_bearer_scheme = HTTPBearer(auto_error=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_messaging_provider() -> MessagingProvider:
    # Phase 1: simulated provider by default. Phase 5 will select by config.
    return _simulated_provider


def get_phone_verification_provider() -> MessagingProvider:
    """Canal d'envoi des codes de preuve de numéro.

    Cloud API quand elle est configurée, simulateur sinon (aucun envoi réseau).
    """
    settings = get_settings()
    if (settings.whatsapp_provider or "").strip().lower() in {"cloud", "meta"}:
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
        )
    return _simulated_provider


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = credentials.credentials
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
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authentifie exclusivement un token `admin_access` de la plateforme."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_admin_access_token(credentials.credentials)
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


def get_transcription_provider() -> AudioTranscriptionProvider | None:
    settings = get_settings()
    provider = (settings.transcription_provider or "none").lower().strip()
    if provider in {"", "none", "disabled"}:
        return None
    if provider == "simulated":
        return _simulated_transcription_provider
    if provider == "rodium":
        rodium_key = (settings.rodium_api_key or "").strip()
        if not rodium_key:
            return None
        return OpenAITranscriptionProvider(
            api_key=rodium_key,
            api_url=f"{settings.rodium_api_url.rstrip('/')}/audio/transcriptions",
            model=settings.rodium_fast_model,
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
        )
    return None
