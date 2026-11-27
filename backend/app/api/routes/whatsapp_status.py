from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db, require_permission
from app.core.config import get_settings
from app.core.rbac import Permission
from app.models.merchant import Business, User
from app.services.authorization_service import require_business_access
from app.services.whatsapp_link_service import (
    WhatsAppLinkError,
    create_link_code,
    list_linked_numbers,
    unlink_numbers,
)

router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])


class LinkCodeRequest(BaseModel):
    business_id: str = Field(..., min_length=1, max_length=36)


def _business_number(settings) -> str:
    return "".join(c for c in settings.whatsapp_display_phone_number or "" if c.isdigit())


def _cloud_configured(settings) -> bool:
    return bool(
        (settings.whatsapp_provider or "").strip().lower() in {"cloud", "meta"}
        and settings.whatsapp_access_token
        and settings.whatsapp_phone_number_id
        and settings.whatsapp_app_secret
    )


@router.get("/status")
def whatsapp_status(
    current_user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> dict:
    """Statut public (sans secret) du canal WhatsApp configuré côté serveur."""
    settings = get_settings()
    configured = _cloud_configured(settings)
    transcription_provider = (settings.transcription_provider or "none").strip().lower()
    transcription_enabled = transcription_provider not in {"", "none", "disabled"}
    if transcription_provider == "openai":
        transcription_enabled = bool(
            (settings.transcription_api_key or "").strip()
            or (settings.stt_api_key or "").strip()
        )
    elif transcription_provider == "rodium":
        transcription_enabled = bool((settings.rodium_api_key or "").strip())
    return {
        "provider": (settings.whatsapp_provider or "simulated").strip().lower(),
        "channel": "whatsapp_cloud" if configured else "simulation",
        "cloud_configured": configured,
        "transcription_provider": transcription_provider,
        "transcription_enabled": transcription_enabled,
        "business_number": _business_number(settings) or None,
        "linked_numbers": list_linked_numbers(db, user=current_user),
    }


@router.post("/link-code")
def create_whatsapp_link_code(
    payload: LinkCodeRequest | None = Body(default=None),
    business_id: str | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
    db: Session = Depends(get_db),
) -> dict:
    """Code à usage unique à envoyer depuis WhatsApp pour relier le numéro."""
    settings = get_settings()
    requested_business_id = business_id or (payload.business_id if payload else None)

    # Le mode simulé reste utilisable pour le développement local, mais seulement
    # avec un business explicitement sélectionné. Sans body, la route se comporte
    # comme l'intégration WhatsApp réelle et exige une configuration Cloud.
    if payload is None and not _cloud_configured(settings):
        raise HTTPException(status_code=503, detail="WhatsApp n'est pas encore configuré.")

    if requested_business_id:
        require_business_access(db, current_user, requested_business_id)
        target_business_id = requested_business_id
    else:
        business = db.execute(
            select(Business)
            .where(Business.owner_user_id == current_user.id)
            .order_by(Business.created_at.asc())
        ).scalars().first()
        if business is None:
            raise HTTPException(status_code=404, detail="Business not found")
        target_business_id = business.id

    try:
        result = create_link_code(
            db, user=current_user, business_id=target_business_id
        )
    except WhatsAppLinkError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    db.commit()

    code = result.code
    message = f"LIER {code}"
    number = _business_number(settings)
    return {
        "code": code,
        "message": message,
        "expires_at": result.expires_at.isoformat(),
        "business_id": result.business_id,
        "instructions": f"Depuis WhatsApp, envoyez : lier {code}",
        "wa_link": f"https://wa.me/{number}?text={quote(message)}" if number else None,
    }


@router.delete("/link")
def unlink_whatsapp(
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
    db: Session = Depends(get_db),
) -> dict:
    """Délie tous les numéros WhatsApp réels du compte (téléphone perdu, etc.)."""
    return {"unlinked": unlink_numbers(db, user=current_user)}
