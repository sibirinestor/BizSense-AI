from fastapi import APIRouter, Depends

from app.api.deps import get_current_verified_user
from app.core.config import get_settings
from app.models.merchant import User

router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])


@router.get("/status")
def whatsapp_status(
    _current_user: User = Depends(get_current_verified_user),
) -> dict:
    """Statut public (sans secret) du canal WhatsApp configuré côté serveur."""
    settings = get_settings()
    provider = (settings.whatsapp_provider or "simulated").lower()
    cloud = provider in {"cloud", "meta"}
    configured = bool(
        settings.whatsapp_access_token
        and settings.whatsapp_phone_number_id
        and settings.whatsapp_app_secret
    )
    transcription_provider = (settings.transcription_provider or "none").lower()
    transcription_enabled = transcription_provider not in {"", "none", "disabled"}
    if transcription_provider == "openai":
        transcription_enabled = bool(
            (settings.transcription_api_key or "").strip()
            or (settings.stt_api_key or "").strip()
        )
    return {
        "provider": provider,
        "channel": "whatsapp_cloud" if cloud and configured else "simulation",
        "cloud_configured": bool(cloud and configured),
        "transcription_provider": transcription_provider,
        "transcription_enabled": transcription_enabled,
    }
