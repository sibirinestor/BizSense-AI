import asyncio
import hmac
import json
import logging
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any
from weakref import WeakValueDictionary

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    get_db,
    get_sale_extraction_provider,
    get_transcription_provider,
)
from app.ai.sale_extraction import SaleExtractionProvider
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.integrations.whatsapp_cloud import (
    WhatsAppCloudError,
    WhatsAppCloudProvider,
    verify_webhook_signature,
)
from app.models.conversation import Message, WebhookEvent
from app.models.enums import MessageDirection, MessageStatus
from app.schemas.conversation import SimulatedInboundMessage
from app.services.message_processor import process_inbound_message
from app.services.whatsapp_link_service import parse_link_command, redeem_link_code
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
_PROCESSING_FAILED = (
    "Je n'ai pas pu traiter ton dernier message et rien n'a été enregistré. "
    "Renvoie-le dans un instant."
)
# Réactions, accusés système… : y répondre consommerait le quota gratuit.
_SILENT_TYPES = {"reaction", "system", "unsupported"}

# Les messages d'un même commerçant sont traités l'un après l'autre.
_sender_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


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
    expected = settings.whatsapp_verify_token
    if (
        mode == "subscribe"
        and token
        and expected
        and hmac.compare_digest(token.encode(), expected.encode())
    ):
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


def _iter_values(payload: dict[str, Any]) -> Iterator[tuple[dict[str, Any], str]]:
    """Génère (value, phone_number_id) depuis un payload Meta."""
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
            yield value, str(phone_number_id or "").strip()


def _sender_name(value: dict[str, Any], wa_id: str) -> str | None:
    contacts = [c for c in value.get("contacts") or [] if isinstance(c, dict)]
    contact = next((c for c in contacts if c.get("wa_id") == wa_id), None)
    if contact is None and len(contacts) == 1:
        contact = contacts[0]
    profile = (contact or {}).get("profile")
    return profile.get("name") if isinstance(profile, dict) else None


def _claim(db: Session, external_id: str, event_type: str | None) -> bool:
    """Réserve le message : un retry ou une livraison concurrente échoue ici."""
    db.add(
        WebhookEvent(
            provider="whatsapp",
            idempotency_key=external_id,
            event_type=(event_type or "unknown")[:64],
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True


def _finish_claim(external_id: str, status: str) -> None:
    with SessionLocal() as db:
        db.execute(
            update(WebhookEvent)
            .where(
                WebhookEvent.provider == "whatsapp",
                WebhookEvent.idempotency_key == external_id,
            )
            .values(status=status, processed_at=datetime.now(timezone.utc))
        )
        db.commit()


_STATUS_RANK = {MessageStatus.SENT: 0, MessageStatus.DELIVERED: 1, MessageStatus.READ: 2}


def _apply_delivery_status(db: Session, item: Any) -> None:
    """Met à jour un message sortant (envoyé, remis, lu, échoué)."""
    if not isinstance(item, dict):
        return
    try:
        new_status = MessageStatus(item.get("status"))
    except ValueError:
        return
    if new_status != MessageStatus.FAILED and new_status not in _STATUS_RANK:
        return
    message = db.execute(
        select(Message).where(
            Message.external_message_id == str(item.get("id")),
            Message.direction == MessageDirection.OUTBOUND,
        )
    ).scalars().first()
    if new_status == MessageStatus.FAILED:
        errors = [e for e in item.get("errors") or [] if isinstance(e, dict)]
        code = errors[0].get("code") if errors else None
        logger.error("WhatsApp delivery failed (Meta code %s)", code)
        if message is not None:
            message.status = MessageStatus.FAILED
            message.error_message = f"Meta code {code}"
    elif (
        message is not None
        and message.status in _STATUS_RANK
        and _STATUS_RANK[new_status] > _STATUS_RANK[message.status]
    ):
        # Meta ne garantit pas l'ordre des statuts : ne jamais revenir en arrière.
        message.status = new_status


async def _handle_message(
    *,
    provider,
    message: dict[str, Any],
    sender_name: str | None,
    phone_number_id: str,
    max_audio_bytes: int,
    transcription_provider: AudioTranscriptionProvider | None,
    sale_extraction_provider: SaleExtractionProvider | None,
) -> None:
    msg_type = message.get("type")
    wa_id = message["from"]
    external_id = message["id"]
    text = None
    media_id = None
    mime_type = None
    audio_bytes = None

    if msg_type in _SILENT_TYPES:
        return

    await provider.mark_read(external_id)

    if msg_type == "text":
        text = ((message.get("text") or {}).get("body") or "").strip()
        if not text:
            return
        link_code = parse_link_command(text)
        if link_code:
            with SessionLocal() as db:
                answer = redeem_link_code(
                    db, code=link_code, wa_id=wa_id, phone_number_id=phone_number_id
                )
            await provider.send_text(wa_id, answer)
            return
    elif msg_type == "audio":
        audio = message.get("audio") or {}
        media_id = audio.get("id")
        mime_type = audio.get("mime_type")
        if not media_id:
            await provider.send_text(wa_id, _AUDIO_UNAVAILABLE)
            return
        try:
            audio_bytes, downloaded_mime = await provider.download_media(
                media_id, max_bytes=max_audio_bytes
            )
            mime_type = mime_type or downloaded_mime
        except WhatsAppCloudError:
            logger.warning("WhatsApp audio download failed for media_id=%s", media_id)
            await provider.send_text(wa_id, _AUDIO_UNAVAILABLE)
            return
    else:
        await provider.send_text(wa_id, _UNSUPPORTED_MESSAGE)
        return

    inbound = SimulatedInboundMessage(
        from_number=wa_id,
        text=text,
        message_type="audio" if msg_type == "audio" else "text",
        media_id=media_id,
        media_mime_type=mime_type,
        media_size_bytes=len(audio_bytes) if audio_bytes else None,
        external_message_id=external_id,
        sender_name=sender_name,
        phone_number_id=phone_number_id,
    )
    with SessionLocal() as db:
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


async def _process_in_background(provider, jobs: list[dict[str, Any]], **context) -> None:
    for job in jobs:
        message = job["message"]
        lock = _sender_locks.setdefault(message["from"], asyncio.Lock())
        async with lock:
            status = "processed"
            try:
                await _handle_message(provider=provider, **job, **context)
            except Exception:
                # Déjà acquitté auprès de Meta : pas de nouvelle livraison, donc
                # prévenir le commerçant plutôt que de perdre son message.
                status = "failed"
                logger.exception(
                    "WhatsApp inbound processing failed for message_id=%s", message["id"]
                )
                try:
                    await provider.send_text(message["from"], _PROCESSING_FAILED)
                except WhatsAppCloudError:
                    logger.warning("WhatsApp failure notice could not be sent")
            try:
                _finish_claim(message["id"], status)
            except Exception:
                logger.exception("WhatsApp event status could not be saved")


@router.post("")
async def receive_whatsapp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    transcription_provider: AudioTranscriptionProvider | None = Depends(
        get_transcription_provider
    ),
    sale_extraction_provider: SaleExtractionProvider | None = Depends(
        get_sale_extraction_provider
    ),
):
    """Acquitte immédiatement Meta ; l'IA et les réponses suivent en arrière-plan."""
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
    jobs: list[dict[str, Any]] = []

    for value, phone_number_id in _iter_values(payload):
        if not phone_number_id or phone_number_id != configured_phone_number_id:
            # Un webhook peut couvrir plusieurs numéros Meta : ne jamais répondre
            # depuis le mauvais numéro ni rattacher le message au mauvais commerce.
            logger.warning("Ignoring WhatsApp event for an unconfigured phone_number_id")
            continue
        for item in value.get("statuses") or []:
            _apply_delivery_status(db, item)
        db.commit()
        for message in value.get("messages") or []:
            if not isinstance(message, dict) or not message.get("id"):
                continue
            wa_id = message.get("from")
            if not wa_id:
                logger.warning("Ignoring WhatsApp message without a phone number")
                continue
            handled += 1
            if not _claim(db, str(message["id"]), message.get("type")):
                logger.info("Duplicate WhatsApp event ignored: %s", message["id"])
                continue
            jobs.append(
                {
                    "message": message,
                    "sender_name": _sender_name(value, wa_id),
                    "phone_number_id": phone_number_id,
                }
            )

    if jobs:
        background_tasks.add_task(
            _process_in_background,
            provider,
            jobs,
            max_audio_bytes=settings.transcription_max_bytes,
            transcription_provider=transcription_provider,
            sale_extraction_provider=sale_extraction_provider,
        )
    return {"status": "received", "handled": handled}
