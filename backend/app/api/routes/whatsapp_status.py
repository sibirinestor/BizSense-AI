from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db, require_permission
from app.core.config import get_settings
from app.core.rbac import Permission
from app.models.merchant import User
from app.services.ai_gateway.registry import model_is_verified
from app.services.authorization_service import (
    get_user_business_ids,
    require_business_access,
    require_membership_permission,
)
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
    raw = (getattr(settings, "whatsapp_business_phone_number", "") or settings.whatsapp_display_phone_number or "")
    return "".join(c for c in raw if c.isdigit())


def _cloud_configured(settings) -> bool:
    return bool(
        (settings.whatsapp_provider or "").strip().lower() in {"cloud", "meta"}
        and settings.whatsapp_access_token
        and settings.whatsapp_phone_number_id
        and settings.whatsapp_app_secret
    )


def _provider_name(settings) -> str:
    return (settings.whatsapp_provider or "simulated").strip().lower()


def _messaging_configured(settings) -> bool:
    """REG-M33 : un canal réel n'est pas que Cloud.

    Baileys/Hybrid passent par la gateway (session liée côté gateway) :
    la liaison doit être proposée dès que le provider serveur est l'un
    d'eux, pas seulement quand Meta Cloud est configuré.
    """
    return _cloud_configured(settings) or _provider_name(settings) in {"baileys", "hybrid"}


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
    _stt_model = ""
    if transcription_provider == "openai":
        transcription_enabled = bool(
            (settings.transcription_api_key or "").strip()
            or (settings.stt_api_key or "").strip()
        )
        _stt_model = (getattr(settings, "transcription_model", "") or "").strip()
    elif transcription_provider == "rodium":
        transcription_enabled = bool((settings.rodium_api_key or "").strip())
        _stt_model = (getattr(settings, "rodium_stt_model", "") or "").strip()
    elif transcription_provider == "groq":
        transcription_enabled = bool(
            (getattr(settings, "groq_api_key", "") or "").strip()
        )
        _stt_model = (getattr(settings, "groq_stt_model", "") or "").strip()
    # La passerelle exige à la fois un modèle vérifié et la paire explicite
    # ``provider:model``. Une allowlist vide n'est jamais une autorisation.
    _allowed_pairs = {
        (access.strip().lower(), model.strip())
        for item in (getattr(settings, "ai_gateway_allowed_models", "") or "").split(",")
        if ":" in item
        for access, model in (item.split(":", 1),)
    }
    if transcription_provider in {"", "none", "disabled", "simulated"}:
        transcription_allowed = True
    else:
        transcription_allowed = bool(
            _stt_model
            and model_is_verified(_stt_model)
            and (transcription_provider, _stt_model) in _allowed_pairs
        )
        transcription_enabled = transcription_enabled and transcription_allowed
    provider = _provider_name(settings)
    messaging_configured = _messaging_configured(settings)
    channel = (
        "whatsapp_cloud"
        if configured
        else "whatsapp_baileys"
        if provider == "baileys"
        else "whatsapp_hybrid"
        if provider == "hybrid"
        else "simulation"
    )
    return {
        "provider": provider,
        "channel": channel,
        "cloud_configured": configured,
        "messaging_configured": messaging_configured,
        "transcription_provider": transcription_provider,
        "transcription_model": _stt_model or None,
        "transcription_enabled": transcription_enabled,
        "transcription_allowed": transcription_allowed,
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
    if payload is None and not _messaging_configured(settings):
        raise HTTPException(status_code=503, detail="WhatsApp n'est pas encore configuré.")

    if requested_business_id:
        require_business_access(db, current_user, requested_business_id)
        target_business_id = requested_business_id
    else:
        business_ids = get_user_business_ids(db, current_user)
        if not business_ids:
            raise HTTPException(status_code=404, detail="Business not found")
        target_business_id = business_ids[0]

    require_membership_permission(
        db, current_user, target_business_id, Permission.FINANCE_WRITE
    )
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
    """Délie tous les numéros WhatsApp réels du compte (téléphone perdu, etc.).

    REG-C2, volontairement sans ``require_membership_permission`` : cette
    opération n'a pas de commerce cible (ni paramètre ni entité chargée) et
    ne supprime que les identités du compte lui-même —
    ``unlink_numbers`` filtre par ``user.id``. Ce n'est pas une écriture
    financière de tenant ; le garde global ``require_permission`` reste.
    """
    return {"unlinked": unlink_numbers(db, user=current_user)}
