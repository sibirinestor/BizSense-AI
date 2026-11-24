import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.api.deps import (
    get_db,
    get_sale_extraction_provider,
    get_transcription_provider,
)
from app.ai.sale_extraction import SaleExtractionProvider
from app.core.config import get_settings
from app.integrations.whatsapp_cloud import (
    WhatsAppCloudError,
    WhatsAppCloudProvider,
    verify_webhook_signature,
)
from app.schemas.conversation import SimulatedInboundMessage
from app.services.message_processor import process_inbound_message
from app.transcription.base import AudioTranscriptionProvider

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks/whatsapp", tags=["whatsapp"])

_CLOUD_PROVIDERS = {"cloud", "meta"}
_UNSUPPORTED_MESSAGE = (
    "Je peux traiter les messages texte et vocaux. "
    "Écris-moi ton opération ou envoie un message vocal."
)
_AUDIO_UNAVAILABLE = (
    "Je n'ai pas pu récupérer ce message vocal. Réessaie, ou écris-moi ton opération."
)


def _is_cloud(provider: str | None) -> bool:
    return (provider or "").strip().lower() in _CLOUD_PROVIDERS


@router.get("")
async def verify_whatsapp_webhook(
    mode: str | None = Query(default=None, alias="hub.mode"),
    token: str | None = Query(default=None, alias="hub.verify_token"),
    challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    """Vérification Meta : renvoie le challenge en texte brut si le jeton correspond."""
    settings = get_settings()
    if not _is_cloud(settings.whatsapp_provider):
        raise HTTPException(
            status_code=503,
            detail="WhatsApp Cloud API is not configured. Use /api/simulate/whatsapp locally.",
        )
    if mode == "subscribe" and token and token == settings.whatsapp_verify_token:
        return PlainTextResponse(challenge or "")
    raise HTTPException(status_code=403, detail="Webhook verification failed")


def _build_provider(settings) -> WhatsAppCloudProvider:
    if not settings.whatsapp_access_token or not settings.whatsapp_phone_number_id:
        raise HTTPException(
            status_code=503,
            detail="WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID are required.",
        )
    return WhatsAppCloudProvider(
        access_token=settings.whatsapp_access_token,
        phone_number_id=settings.whatsapp_phone_number_id,
        api_version=settings.whatsapp_api_version,
        base_url=settings.whatsapp_graph_base_url,
        timeout_seconds=float(settings.whatsapp_timeout_seconds),
    )


def _extract_messages(payload: dict[str, Any]):
    """Génère (message, phone_number_id, sender_name) depuis un payload Meta."""
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            value = change.get("value") or {}
            if not isinstance(value, dict):
                continue
            metadata = value.get("metadata") or {}
            phone_number_id = metadata.get("phone_number_id") if isinstance(metadata, dict) else None
            contacts = value.get("contacts") or []
            sender_name = None
            if contacts and isinstance(contacts[0], dict):
                profile = contacts[0].get("profile") or {}
                if isinstance(profile, dict):
                    sender_name = profile.get("name")
            for message in value.get("messages") or []:
                if isinstance(message, dict):
                    yield message, phone_number_id, sender_name


@router.post("")
async def receive_whatsapp_webhook(
    request: Request,
    db: Session = Depends(get_db),
    transcription_provider: AudioTranscriptionProvider | None = Depends(
        get_transcription_provider
    ),
    sale_extraction_provider: SaleExtractionProvider | None = Depends(
        get_sale_extraction_provider
    ),
):
    settings = get_settings()
    if not _is_cloud(settings.whatsapp_provider):
        raise HTTPException(
            status_code=503,
            detail="WhatsApp Cloud API is not configured. Use /api/simulate/whatsapp locally.",
        )
    if not settings.whatsapp_app_secret:
        raise HTTPException(
            status_code=503,
            detail="WHATSAPP_APP_SECRET is required to verify webhook signatures.",
        )

    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_webhook_signature(raw_body, signature, settings.whatsapp_app_secret):
        raise HTTPException(status_code=403, detail="Invalid webhook signature")

    try:
        payload = json.loads(raw_body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid webhook payload")
    if payload.get("object") != "whatsapp_business_account":
        return {"status": "ignored", "handled": 0}

    configured_phone_number_id = (settings.whatsapp_phone_number_id or "").strip()
    provider = _build_provider(settings)
    handled = 0

    for message, phone_number_id, sender_name in _extract_messages(payload):
        msg_type = message.get("type")
        wa_id = message.get("from")
        external_id = message.get("id")
        if not wa_id or not external_id:
            continue
        if str(phone_number_id or "").strip() != configured_phone_number_id:
            # Un webhook peut couvrir plusieurs numéros Meta : ne jamais répondre
            # depuis le mauvais numéro ni rattacher le message au mauvais commerce.
            logger.warning("Ignoring WhatsApp message for an unconfigured phone_number_id")
            continue

        text = None
        media_id = None
        mime_type = None
        message_type = "text"
        audio_bytes = None

        if msg_type == "text":
            text = ((message.get("text") or {}).get("body") or "").strip()
            if not text:
                continue
        elif msg_type == "audio":
            message_type = "audio"
            audio = message.get("audio") or {}
            media_id = audio.get("id")
            mime_type = audio.get("mime_type")
            if not media_id:
                await provider.send_text(wa_id, _AUDIO_UNAVAILABLE)
                continue
            try:
                audio_bytes, downloaded_mime = await provider.download_media(
                    media_id, max_bytes=settings.transcription_max_bytes
                )
                mime_type = mime_type or downloaded_mime
            except WhatsAppCloudError:
                logger.warning("WhatsApp audio download failed for media_id=%s", media_id)
                await provider.send_text(wa_id, _AUDIO_UNAVAILABLE)
                continue
        else:
            await provider.send_text(wa_id, _UNSUPPORTED_MESSAGE)
            handled += 1
            continue

        inbound = SimulatedInboundMessage(
            from_number=wa_id,
            text=text,
            message_type=message_type,
            media_id=media_id,
            media_mime_type=mime_type,
            media_size_bytes=len(audio_bytes) if audio_bytes else None,
            external_message_id=external_id,
            sender_name=sender_name,
            phone_number_id=phone_number_id,
        )

        try:
            await process_inbound_message(
                db,
                provider=provider,
                payload=inbound,
                channel="whatsapp",
                authenticated_user=None,
                transcription_provider=transcription_provider,
                sale_extraction_provider=sale_extraction_provider,
                audio_bytes_override=audio_bytes,
            )
        except Exception:
            logger.exception("WhatsApp inbound processing failed for message_id=%s", external_id)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Inbound processing failed",
            )
        handled += 1

    return {"status": "received", "handled": handled}
