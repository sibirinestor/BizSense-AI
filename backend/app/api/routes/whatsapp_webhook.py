import asyncio
import hmac
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from weakref import WeakValueDictionary

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    get_db,
    get_financial_analysis_provider,
    get_sale_extraction_provider,
    get_transcription_provider,
)
from app.ai.sale_extraction import SaleExtractionProvider
from app.services.financial_analysis_provider import FinancialAnalysisProvider
from app.core.config import get_settings
from app.core.rate_limit import LoginRateLimiter
from app.db.session import SessionLocal
from app.integrations.whatsapp_cloud import (
    WhatsAppCloudError,
    WhatsAppCloudProvider,
    verify_webhook_signature,
)
from app.integrations.whatsapp_events import (
    WhatsAppEventKind,
    WhatsAppMessageKind,
    extract_interactive_reply,
    normalize_message,
    normalize_status,
    normalize_webhook_payload,
)
from app.models.conversation import WebhookEvent
from app.models.enums import MessageType
from app.schemas.conversation import SimulatedInboundMessage
from app.services.document_extraction import (
    DocumentExtractionError,
    extract_document_text,
)
from app.services.conversation_locks import conversation_serialized
from app.services.message_processor import process_inbound_message
from app.services.tts import build_speech_provider, synthesize_reply_audio
from app.services.whatsapp_link_service import parse_link_command, redeem_link_code
from app.services.whatsapp_status_handler import apply_status_event
from app.transcription.base import AudioTranscriptionProvider

logger = logging.getLogger(__name__)

# Chemins servis par la même route, sans préfixe de routeur :
# - /webhooks/whatsapp      : chemin canonique documenté (docs/ENDPOINTS.md) ;
# - /webhook/whatsapp       : alias singulier, utilisé par certaines
#                             configurations Meta et par les tests manuels ;
# - /api/*                  : variante historique derrière le proxy Pages.
# Toute modification doit être répercutée dans _is_proxy_exempt_path() et
# _maintenance_gate() de app/main.py, ainsi que dans les tests de non-régression.
router = APIRouter(tags=["whatsapp"])

WHATSAPP_WEBHOOK_PATHS = frozenset(
    {
        "/webhooks/whatsapp",
        "/webhook/whatsapp",
        "/api/webhooks/whatsapp",
        "/api/webhook/whatsapp",
    }
)

_CLOUD_PROVIDERS = {"cloud", "meta"}
_UNSUPPORTED_MESSAGE = (
    "Je peux traiter les messages texte, vocaux, les photos et les PDF. "
    "Écris-moi ton opération, envoie un vocal, une photo ou un PDF."
)
_AUDIO_UNAVAILABLE = (
    "Je n'ai pas pu récupérer ce message vocal. Réessaie, ou écris-moi ton opération."
)
_PROCESSING_FAILED = (
    "Je n'ai pas pu traiter ton dernier message et rien n'a été enregistré. "
    "Renvoie-le dans un instant."
)
# Un webhook Meta est petit. Refuser un corps démesuré évite de charger en
# mémoire une requête malveillante avant même de vérifier sa signature.
_MAX_WEBHOOK_BYTES = 1_000_000
# Les événements non terminés sont repris au démarrage, sur 24 h seulement.
_RECOVERY_WINDOW = timedelta(hours=24)

# Les messages d'un même commerçant sont traités l'un après l'autre **dans
# ce processus**. Avec plusieurs instances API, deux messages du même expéditeur
# peuvent être traités en parallèle : la revendication en base empêche le double
# traitement d'un même message, pas le désordre entre deux messages distincts.
# Une sérialisation inter-instances demanderait un verrou partagé (Redis) ;
# ce n'est pas nécessaire au MVP mono-instance et c'est documenté comme limite.
_sender_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def _is_cloud(provider: str | None) -> bool:
    return (provider or "").strip().lower() in _CLOUD_PROVIDERS


@router.get("/webhooks/whatsapp")
@router.get("/webhook/whatsapp")
@router.get("/api/webhooks/whatsapp")
@router.get("/api/webhook/whatsapp")
async def verify_whatsapp_webhook(
    mode: str | None = Query(default=None, alias="hub.mode"),
    token: str | None = Query(default=None, alias="hub.verify_token"),
    challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    """Vérification Meta : renvoie le challenge en texte brut si le jeton correspond."""
    settings = get_settings()
    if not _is_cloud(settings.whatsapp_provider) and (settings.whatsapp_provider or "").strip().lower() != "hybrid":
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
        max_attempts=int(getattr(settings, "whatsapp_max_attempts", 3)),
        retry_backoff_seconds=float(
            getattr(settings, "whatsapp_retry_backoff_seconds", 0.5)
        ),
        retry_max_backoff_seconds=float(
            getattr(settings, "whatsapp_retry_max_backoff_seconds", 4.0)
        ),
    )


def interactive_reply_text(message: dict[str, Any]) -> str | None:
    """Texte équivalent d'une réponse bouton/liste.

    Les identifiants sont soit `menu:1` … `menu:7`, soit
    `confirm:<pending>:confirm|modify|cancel` ou `cancel:<pending>:confirm|cancel`.
    Le gestionnaire vérifie l'appartenance au pending avant toute action.
    """
    reply_id, reply_title = extract_interactive_reply(message)
    return reply_id or reply_title


# Limiteur local par IP. En production multi-instances, un limiteur partagé
# (Redis/DB) reste nécessaire ; cette protection évite déjà les rafales.
_WEBHOOK_LIMITERS: dict[int, LoginRateLimiter] = {}


def _webhook_limiter(limit: int) -> LoginRateLimiter:
    return _WEBHOOK_LIMITERS.setdefault(
        limit, LoginRateLimiter(max_attempts=limit, window_seconds=60)
    )


def _enforce_webhook_rate_limit(request: Request, settings) -> None:
    limit = max(1, int(getattr(settings, "whatsapp_webhook_rate_limit_per_minute", 600)))
    client = request.client
    key = client.host if client and client.host else "unknown"
    limiter = _webhook_limiter(limit)
    if limiter.is_blocked(key):
        raise HTTPException(status_code=429, detail="Too many webhook requests")
    limiter.record_failure(key)


def _claim(
    db: Session, external_id: str, event_type: str | None, job: dict[str, Any]
) -> bool:
    """Réserve le message : un retry ou une livraison concurrente échoue ici.

    Le job est stocké avec l'événement pour pouvoir le reprendre si le serveur
    redémarre entre l'acquittement Meta et la réponse au commerçant.
    """
    db.add(
        WebhookEvent(
            provider="whatsapp",
            idempotency_key=external_id,
            event_type=(event_type or "unknown")[:64],
            payload=json.dumps(job, ensure_ascii=False, default=str),
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True


def _finish_claim(
    external_id: str, status: str, *, error_message: str | None = None
) -> None:
    with SessionLocal() as db:
        db.execute(
            update(WebhookEvent)
            .where(
                WebhookEvent.provider == "whatsapp",
                WebhookEvent.idempotency_key == external_id,
            )
            .values(
                status=status,
                processed_at=datetime.now(timezone.utc),
                error_message=(error_message or "")[:500] or None,
                # Le contenu du message n'est conservé que tant qu'il peut être
                # repris. Une fois traité, il ne reste pas dupliqué en base.
                payload=None,
            )
        )
        db.commit()


def _apply_delivery_status(db: Session, item: Any) -> None:
    """Compatibilité : applique un statut brut sans filtrage tenant.

    Le webhook utilise directement ``apply_status_event`` avec le
    ``phone_number_id`` du canal. Ce wrapper reste pour les appels internes et
    les tests historiques.
    """
    status = normalize_status(item)
    if status is None:
        return
    apply_status_event(db, status)


async def _maybe_send_voice_reply(provider, wa_id: str, result) -> None:
    """Réponse vocale complémentaire après un vocal entrant (canal Cloud).

    Best-effort absolu : TTS non configuré, fournisseur sans upload/audio ou
    tout échec laissent la réponse texte déjà envoyée comme seule vérité —
    jamais d'erreur visible ni de doublon contradictoire.
    """
    try:
        speech = build_speech_provider(get_settings())
        if speech is None:
            return
        upload_media = getattr(provider, "upload_media", None)
        send_audio = getattr(provider, "send_audio", None)
        if upload_media is None or send_audio is None:
            return
        outbound = [
            body
            for message in getattr(result, "outbound_messages", []) or []
            if (body := getattr(message, "body_text", None))
        ]
        if not outbound:
            return
        max_chars = int(getattr(get_settings(), "tts_max_chars", 1200) or 1200)
        audio = await synthesize_reply_audio(speech, outbound[-1], max_chars=max_chars)
        if not audio:
            return
        media_id = await upload_media(
            filename="reponse.ogg", content=audio, mime_type="audio/ogg"
        )
        await send_audio(wa_id, media_id=media_id, voice=True)
    except Exception:  # noqa: BLE001 - le vocal est un complément, jamais un chemin critique
        logger.warning("WhatsApp voice reply failed; text reply already sent")


async def _handle_message(
    *,
    provider,
    message: dict[str, Any],
    sender_name: str | None,
    phone_number_id: str,
    max_audio_bytes: int,
    transcription_provider: AudioTranscriptionProvider | None,
    sale_extraction_provider: SaleExtractionProvider | None,
    financial_analysis_provider: FinancialAnalysisProvider | None = None,
) -> None:
    normalized = normalize_message(
        message,
        sender_name=sender_name,
        phone_number_id=phone_number_id,
    )
    if normalized is None:
        return
    if normalized.is_silent:
        return

    wa_id = normalized.contact_id
    external_id = normalized.external_message_id
    text = normalized.text
    media_id = normalized.media_id
    mime_type = normalized.media_mime_type
    audio_bytes = None

    await provider.mark_read(external_id)

    if normalized.message_type is WhatsAppMessageKind.TEXT:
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
    elif normalized.message_type is WhatsAppMessageKind.AUDIO:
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
    elif normalized.message_type is WhatsAppMessageKind.INTERACTIVE:
        # Meta n'accepte pas nos propres boutons comme texte : on relit l'id
        # choisi et on le traite comme s'il avait été tapé.
        if not text:
            await provider.send_text(wa_id, _UNSUPPORTED_MESSAGE)
            return
        link_code = parse_link_command(text)
        if link_code:
            with SessionLocal() as db:
                answer = redeem_link_code(
                    db, code=link_code, wa_id=wa_id, phone_number_id=phone_number_id
                )
            await provider.send_text(wa_id, answer)
            return
    elif normalized.message_type in {WhatsAppMessageKind.IMAGE, WhatsAppMessageKind.DOCUMENT}:
        # Parité Baileys/Meta : même extraction de texte, même pipeline —
        # le document propose, l'utilisateur confirme, rien n'est écrit seul.
        if not media_id:
            await provider.send_text(wa_id, _UNSUPPORTED_MESSAGE)
            return
        try:
            data, downloaded_mime = await provider.download_media(
                media_id, max_bytes=max_audio_bytes
            )
        except WhatsAppCloudError:
            logger.warning("WhatsApp document download failed for media_id=%s", media_id)
            await provider.send_text(
                wa_id,
                "Je n'ai pas pu lire ce document. Réessaie avec une photo nette ou un PDF.",
            )
            return
        try:
            extracted = extract_document_text(
                data, mime_type=mime_type or downloaded_mime or ""
            )
        except DocumentExtractionError as exc:
            await provider.send_text(wa_id, exc.message)
            return
        caption = (normalized.media_caption or "").strip()
        text = f"{caption}\n{extracted}" if caption else extracted
    else:
        # Types inconnus (vidéo, stickers…) : réponse claire, sans
        # téléchargement ni interprétation métier.
        await provider.send_text(wa_id, _UNSUPPORTED_MESSAGE)
        return

    if normalized.message_type is WhatsAppMessageKind.AUDIO:
        message_type = MessageType.AUDIO
    elif normalized.message_type is WhatsAppMessageKind.INTERACTIVE:
        message_type = MessageType.INTERACTIVE
    else:
        message_type = MessageType.TEXT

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
        provider_timestamp=normalized.timestamp,
    )
    # Même primitive de sérialisation que les autres canaux : un expéditeur
    # donné ne peut pas créer deux aperçus concurrents via ce canal.
    async with conversation_serialized(f"whatsapp:{wa_id}"):
        with SessionLocal() as db:
            result = await process_inbound_message(
                db,
                provider=provider,
                payload=inbound,
                channel="whatsapp",
                authenticated_user=None,
                transcription_provider=transcription_provider,
                sale_extraction_provider=sale_extraction_provider,
                financial_analysis_provider=financial_analysis_provider,
                audio_bytes_override=audio_bytes,
            )
    if normalized.message_type is WhatsAppMessageKind.AUDIO:
        await _maybe_send_voice_reply(provider, wa_id, result)


async def _process_in_background(provider, jobs: list[dict[str, Any]], **context) -> None:
    for job in jobs:
        message = job["message"]
        lock = _sender_locks.setdefault(message["from"], asyncio.Lock())
        async with lock:
            status = "processed"
            error_name: str | None = None
            try:
                await _handle_message(provider=provider, **job, **context)
            except Exception as exc:
                # Déjà acquitté auprès de Meta : pas de nouvelle livraison, donc
                # prévenir le commerçant plutôt que de perdre son message.
                status = "failed"
                error_name = type(exc).__name__
                logger.exception(
                    "WhatsApp inbound processing failed for message_id=%s", message["id"]
                )
                try:
                    await provider.send_text(message["from"], _PROCESSING_FAILED)
                except WhatsAppCloudError:
                    logger.warning("WhatsApp failure notice could not be sent")
            try:
                _finish_claim(message["id"], status, error_message=error_name)
            except Exception:
                logger.exception("WhatsApp event status could not be saved")


@router.post("/webhooks/whatsapp")
@router.post("/webhook/whatsapp")
@router.post("/api/webhooks/whatsapp")
@router.post("/api/webhook/whatsapp")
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
    financial_analysis_provider: FinancialAnalysisProvider | None = Depends(
        get_financial_analysis_provider
    ),
):
    """Acquitte immédiatement Meta ; l'IA et les réponses suivent en arrière-plan."""
    settings = get_settings()
    provider_name = (settings.whatsapp_provider or "").strip().lower()
    if not _is_cloud(provider_name) and provider_name != "hybrid":
        raise HTTPException(
            status_code=503,
            detail="WhatsApp Cloud API is not configured. Use /api/simulate/whatsapp locally.",
        )
    if not settings.whatsapp_app_secret:
        raise HTTPException(
            status_code=503,
            detail="WHATSAPP_APP_SECRET is required to verify webhook signatures.",
        )
    _enforce_webhook_rate_limit(request, settings)

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > _MAX_WEBHOOK_BYTES:
                raise HTTPException(status_code=413, detail="Webhook payload too large")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length")

    raw_body = await request.body()
    if len(raw_body) > _MAX_WEBHOOK_BYTES:
        raise HTTPException(status_code=413, detail="Webhook payload too large")
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_webhook_signature(raw_body, signature, settings.whatsapp_app_secret):
        raise HTTPException(status_code=403, detail="Invalid webhook signature")

    try:
        payload = json.loads(raw_body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid webhook payload")

    if provider_name == "hybrid":
        # Coexistence : l'entrée arrive par Baileys (gateway). Acquitter
        # l'événement Meta sans le traiter évite les réponses en double ;
        # les interactifs sortants partent par l'API Cloud (provider hybride).
        return {"status": "ignored_hybrid_inbound_via_baileys", "handled": 0}

    batch = normalize_webhook_payload(payload)
    if not batch.object_ok:
        return {"status": "ignored", "handled": 0}
    if batch.invalid:
        logger.warning("WhatsApp webhook contained %s invalid event(s)", batch.invalid)

    configured_phone_number_id = (settings.whatsapp_phone_number_id or "").strip()
    provider = _build_provider(settings)
    handled = 0
    jobs: list[dict[str, Any]] = []

    for event in batch.events:
        phone_number_id = (event.channel.phone_number_id or "").strip()
        if not phone_number_id or phone_number_id != configured_phone_number_id:
            # Un webhook peut couvrir plusieurs numéros Meta : ne jamais répondre
            # depuis le mauvais numéro ni rattacher le message au mauvais commerce.
            logger.warning("Ignoring WhatsApp event for an unconfigured phone_number_id")
            continue

        if event.kind is WhatsAppEventKind.STATUS:
            if event.status is None:
                continue
            result = apply_status_event(
                db, event.status, phone_number_id=phone_number_id
            )
            # Commit immédiat : un doublon de message plus loin dans le même
            # payload ne doit pas annuler ce statut via un rollback d'unicité.
            db.commit()
            if result.applied:
                logger.info("WhatsApp delivery status updated: %s", event.status.status)
            continue

        if event.kind is not WhatsAppEventKind.MESSAGE or event.message is None:
            continue
        normalized = event.message
        handled += 1
        job = {
            "message": dict(normalized.raw),
            "sender_name": normalized.sender_name,
            "phone_number_id": phone_number_id,
        }
        if not _claim(
            db, normalized.external_message_id, normalized.meta_type, job
        ):
            logger.info(
                "Duplicate WhatsApp event ignored: %s",
                normalized.external_message_id,
            )
            continue
        jobs.append(job)

    db.commit()

    if jobs:
        background_tasks.add_task(
            _process_in_background,
            provider,
            jobs,
            max_audio_bytes=settings.transcription_max_bytes,
            transcription_provider=transcription_provider,
            sale_extraction_provider=sale_extraction_provider,
            financial_analysis_provider=financial_analysis_provider,
        )
    return {"status": "received", "handled": handled}


async def recover_pending_events() -> int:
    """Reprend les messages acquittés mais non traités avant un redémarrage.

    Appelé au démarrage, avant que le service ne reçoive du trafic. Un message
    déjà traité est ignoré par la déduplication de ``process_inbound_message``.
    """
    settings = get_settings()
    if not _is_cloud(settings.whatsapp_provider) or not settings.whatsapp_app_secret:
        return 0

    now = datetime.now(timezone.utc)
    cutoff = now - _RECOVERY_WINDOW
    with SessionLocal() as db:
        # Au-delà de la fenêtre, le message n'est plus reprenable : effacer son
        # contenu plutôt que le conserver indéfiniment en base.
        db.execute(
            update(WebhookEvent)
            .where(
                WebhookEvent.provider == "whatsapp",
                WebhookEvent.status.in_({"received", "processing"}),
                WebhookEvent.received_at < cutoff,
            )
            .values(
                status="expired",
                processed_at=now,
                error_message="recovery_window_exceeded",
                payload=None,
            )
        )
        db.commit()
        events = db.execute(
            select(WebhookEvent)
            .where(
                WebhookEvent.provider == "whatsapp",
                WebhookEvent.status.in_({"received", "processing"}),
                WebhookEvent.received_at >= cutoff,
                WebhookEvent.payload.is_not(None),
            )
            .order_by(WebhookEvent.received_at.asc())
            .limit(200)
        ).scalars().all()

    jobs: list[dict[str, Any]] = []
    for event in events:
        try:
            job = json.loads(event.payload or "")
        except ValueError:
            logger.warning("Unreadable WhatsApp event payload: %s", event.idempotency_key)
            _finish_claim(event.idempotency_key, "failed", error_message="invalid_payload")
            continue
        message = job.get("message") if isinstance(job, dict) else None
        if not isinstance(message, dict) or not message.get("id") or not message.get("from"):
            logger.warning("Incomplete WhatsApp event payload: %s", event.idempotency_key)
            _finish_claim(event.idempotency_key, "failed", error_message="invalid_job")
            continue
        jobs.append(job)

    if not jobs:
        return 0

    logger.info("Resuming %s WhatsApp message(s) after restart", len(jobs))
    provider = _build_provider(settings)
    await _process_in_background(
        provider,
        jobs,
        max_audio_bytes=settings.transcription_max_bytes,
        transcription_provider=get_transcription_provider(),
        sale_extraction_provider=get_sale_extraction_provider(),
        financial_analysis_provider=get_financial_analysis_provider(),
    )
    return len(jobs)
