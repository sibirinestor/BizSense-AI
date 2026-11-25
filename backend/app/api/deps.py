from collections.abc import Generator

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.ai.sale_extraction import (
    SaleExtractionProvider,
    SimulatedSaleExtractionProvider,
    build_sale_extraction_provider,
)
from app.core.config import get_settings
from app.core.rbac import Permission, has_permission
from app.core.security import AuthError, decode_access_token, password_fingerprint
from app.db.session import SessionLocal
from app.messaging.base import MessagingProvider
from app.messaging.simulated import SimulatedWhatsAppProvider
from app.models.merchant import User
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
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")
    return current_user


def get_current_verified_user(current_user: User = Depends(get_current_active_user)) -> User:
    if not current_user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account verification required",
        )
    return current_user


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
