from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.config import get_settings
from app.core.rbac import Permission

router = APIRouter(prefix="/api/admin/integrations", tags=["admin-integrations"])


def _entry(name: str, configured: bool, status: str, checked: bool, error: str | None = None) -> dict:
    return {
        "service": name,
        "configured": configured,
        "status": status,
        "available": True if status == "available" else (False if status == "unavailable" else None),
        "last_check_at": datetime.now(timezone.utc).isoformat() if checked else None,
        "last_error": error,
    }


@router.get("")
def integration_status(
    _admin=Depends(require_admin_permission(Permission.ADMIN_INTEGRATION_READ)),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    provider = (settings.whatsapp_provider or "simulated").strip().lower()
    whatsapp_configured = bool(
        provider in {"cloud", "meta"}
        and settings.whatsapp_access_token
        and settings.whatsapp_phone_number_id
        and settings.whatsapp_app_secret
    )
    rodium_configured = bool(settings.rodium_api_key and settings.rodium_model)
    transcription_configured = bool(
        settings.transcription_provider not in {"", "none", "disabled"}
        and (settings.transcription_api_key or settings.stt_api_key)
    )
    email_configured = bool(
        settings.email_provider == "smtp" and settings.smtp_host and settings.smtp_from
    )

    try:
        db.execute(text("SELECT 1"))
        database = _entry("database", True, "available", checked=True)
    except Exception:
        database = _entry("database", True, "unavailable", checked=True, error="Database check failed")

    return {
        "services": [
            _entry(
                "whatsapp_cloud",
                whatsapp_configured,
                "configured_unverified" if whatsapp_configured else "not_configured",
                checked=False,
            ),
            _entry(
                "rodium",
                rodium_configured,
                "configured_unverified" if rodium_configured else "not_configured",
                checked=False,
            ),
            _entry(
                "transcription",
                transcription_configured,
                "configured_unverified" if transcription_configured else "not_configured",
                checked=False,
            ),
            database,
            _entry("backend_api", True, "available", checked=True),
            _entry(
                "email",
                email_configured,
                "configured_unverified" if email_configured else "not_configured",
                checked=False,
            ),
        ],
        "note": "Aucun appel externe n'est lancé par cette route. Les services non vérifiés restent marqués configured_unverified.",
    }
