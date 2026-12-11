from __future__ import annotations

import hmac
import json
import re
from typing import Any

from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.ai.sale_extraction import SaleExtractionProvider
from app.api.deps import (
    get_db,
    get_financial_analysis_provider,
    get_sale_extraction_provider,
    get_transcription_provider,
)
from app.core.client_ip import resolve_client_ip
from app.core.config import get_settings
from app.core.rate_limit import RateLimitUnavailable, SharedRateLimiter
from app.integrations.whatsapp_cloud import WhatsAppCloudProvider
from app.messaging.base import MessagingProvider
from app.messaging.hybrid import HybridBaileysCloudProvider
from app.models.enums import MessageType
from app.models.merchant import Business, User
from app.services.conversation_locks import conversation_serialized
from app.services.conversation_service import get_or_create_conversation
from app.services.financial_analysis_provider import FinancialAnalysisProvider
from app.services.message_processor import process_inbound_message
from app.schemas.conversation import SimulatedInboundMessage

router = APIRouter(prefix="/api/internal/whatsapp", tags=["internal-whatsapp"])
_BODY_LIMIT = 16 * 1024
_MESSAGE_LIMIT = 4_096
_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_PHONE_PATTERN = re.compile(r"^\+?[1-9][0-9]{7,14}$")
_ip_limiter = SharedRateLimiter(max_attempts=60, window_seconds=60, prefix="baileys-auth-ip")
_rate_limiter = SharedRateLimiter(
    max_attempts=get_settings().baileys_rate_limit_per_minute,
    window_seconds=60,
    prefix="baileys-turn",
)


class TurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    from_number: str = Field(min_length=8, max_length=16)
    external_message_id: str = Field(min_length=8, max_length=128)
    text: str = Field(min_length=1, max_length=_MESSAGE_LIMIT)

    @field_validator("from_number")
    @classmethod
    def valid_phone(cls, value: str) -> str:
        if not _PHONE_PATTERN.fullmatch(value):
            raise ValueError("invalid sender")
        return value.removeprefix("+")

    @field_validator("external_message_id")
    @classmethod
    def valid_message_id(cls, value: str) -> str:
        if not _ID_PATTERN.fullmatch(value):
            raise ValueError("invalid message id")
        return value

    @field_validator("text")
    @classmethod
    def non_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("empty message")
        return value


class CollectorProvider(MessagingProvider):
    channel = "baileys"
    # Baileys reçoit les boutons/listes interactifs ; le texte complet reste
    # en repli pour les clients qui ne les affichent pas.
    supports_interactive = True

    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        self.messages.append({"to": to, "body": body, "kind": "text"})
        return {"accepted": True}

    async def send_interactive(
        self,
        to: str,
        *,
        body: str,
        buttons: list[dict] | None = None,
        sections: list[dict] | None = None,
        list_button: str | None = None,
        header: str | None = None,
        footer: str | None = None,
        fallback_text: str | None = None,
        metadata: dict | None = None,
    ) -> dict:
        interactive = {
            "buttons": buttons,
            "sections": sections,
            "list_button": list_button,
            "header": header,
            "footer": footer,
        }
        self.messages.append(
            {
                "to": to,
                "body": body,
                "kind": "interactive",
                "interactive": interactive,
                "fallback_text": fallback_text or body,
            }
        )
        return {"accepted": True}


def _make_turn_provider(settings) -> MessagingProvider:
    """Provider d'un tour Baileys : collecteur simple, ou hybride si configuré.

    Hybride (``WHATSAPP_PROVIDER=hybrid``) : les textes restent collectés
    pour la gateway Baileys ; les interactifs partent par l'API Cloud Meta
    (boutons/listes natifs) et sont marqués ``cloud_sent`` pour que la
    gateway ne les renvoie pas en double."""
    if (settings.whatsapp_provider or "").strip().lower() == "hybrid":
        token = (settings.whatsapp_access_token or "").strip()
        phone_id = (settings.whatsapp_phone_number_id or "").strip()
        if token and phone_id:
            cloud = WhatsAppCloudProvider(
                access_token=token,
                phone_number_id=phone_id,
                api_version=settings.whatsapp_api_version or "v26.0",
            )
            return HybridBaileysCloudProvider(cloud)
    return CollectorProvider()


def _sender_mapping(settings, sender: str) -> tuple[str, str] | None:
    try:
        configured = json.loads(settings.baileys_demo_mappings_json or "{}")
    except (TypeError, ValueError):
        return None
    if not isinstance(configured, dict):
        return None
    mapping = configured.get(sender)
    if not isinstance(mapping, dict):
        # Fallback for test deployments: any sender maps to the demo commerce
        # when a wildcard "*" entry is configured. Disabled outside local/dev
        # environments so a misconfigured production deployment can never grant
        # implicit access to the demo commerce to arbitrary senders.
        from app.core.config import get_settings

        env = (get_settings().app_env or "").strip().lower()
        if env in {"dev", "development", "local", "test", "testing"}:
            mapping = configured.get("*")
        else:
            mapping = None
    if not isinstance(mapping, dict):
        return None
    user_id, business_id = mapping.get("user_id"), mapping.get("business_id")
    if not isinstance(user_id, str) or not user_id or not isinstance(business_id, str) or not business_id:
        return None
    return user_id, business_id


async def _read_limited_json(request: Request) -> TurnRequest:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > _BODY_LIMIT:
                raise HTTPException(status_code=413, detail="Request body too large")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid content length") from None
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > _BODY_LIMIT:
            raise HTTPException(status_code=413, detail="Request body too large")
    try:
        return TurnRequest.model_validate_json(chunks)
    except ValidationError:
        raise HTTPException(status_code=422, detail="Invalid WhatsApp turn") from None


def _authorize_internal_request(request: Request, internal_token: str | None):
    """Gardes communes des routes internes Baileys (IP, token, kill-switch)."""
    settings = get_settings()
    peer = getattr(request.client, "host", None)
    client_ip = resolve_client_ip(peer, request.headers.get("x-forwarded-for"), settings.forwarded_allow_ips)
    try:
        if _ip_limiter.consume(client_ip):
            raise HTTPException(status_code=429, detail="Rate limit exceeded")
    except RateLimitUnavailable:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable") from None

    expected = (settings.baileys_internal_token or "").strip()
    if not expected or len(expected) < 32 or not internal_token or not hmac.compare_digest(
        internal_token.encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    proxy_secret = (settings.proxy_shared_secret or "").strip()
    if proxy_secret and hmac.compare_digest(
        expected.encode("utf-8"), proxy_secret.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service unavailable",
        )
    if not settings.baileys_internal_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    env = (settings.app_env or "").strip().lower()
    if env in {"prod", "production"} and len(expected) < 48:
        # Production : le gateway Baileys n'est accepté qu'avec un jeton dédié
        # long (48+ caractères), en plus du kill-switch ci-dessus et du mapping
        # explicite par numéro (aucun wildcard en production, voir
        # _sender_mapping). Repli fermé : 404, comme si la route n'existait pas.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    return settings


def _resolve_mapped_sender(db: Session, settings, sender: str):
    """Résout le mapping démo explicite ; (None, None) si l'expéditeur n'est pas mappé.

    Un expéditeur non mappé n'est pas rejeté : il entre dans le parcours
    d'inscription WhatsApp-first (nouvel utilisateur) ou est reconnu comme
    compte existant. Cela évite de bloquer les nouveaux numéros de test.
    """
    mapped_ids = _sender_mapping(settings, sender)
    if mapped_ids is None:
        return None, None
    user_id, business_id = mapped_ids
    user = db.get(User, user_id)
    business = db.get(Business, business_id)
    if (
        user is None
        or not user.is_active
        or not user.is_verified
        or business is None
        or business.owner_user_id != user.id
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Demo mapping invalid")
    return user, business


async def _execute_turn(
    db: Session,
    settings,
    *,
    sender: str,
    inbound: SimulatedInboundMessage,
    sale_extraction_provider: SaleExtractionProvider | None,
    financial_analysis_provider: FinancialAnalysisProvider | None,
    transcription_provider: Any = None,
    audio_bytes_override: bytes | None = None,
) -> dict[str, Any]:
    """Pipeline commun aux tours texte et audio de la gateway Baileys.

    Résolution de l'expéditeur mappé, limiteur de débit, conversation
    pré-créée uniquement pour les expéditeurs mappés (les nouveaux numéros
    passent par l'onboarding dans ``process_inbound_message``), sérialisation
    par conversation, puis traitement. Retourne les messages collectés par
    le provider du tour — c'est la gateway qui les envoie sur son socket.
    """
    authenticated_user, business = _resolve_mapped_sender(db, settings, sender)

    try:
        if _rate_limiter.consume(sender, db=db):
            raise HTTPException(status_code=429, detail="Rate limit exceeded")
    except RateLimitUnavailable:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable") from None

    provider = _make_turn_provider(settings)

    conversation = None
    if business is not None:
        conversation, _ = get_or_create_conversation(
            db,
            business=business,
            channel="baileys_demo",
            channel_user_id=sender,
        )

    lock_key = f"baileys:{business.id if business is not None else 'onboarding'}:{sender}"
    extra_kwargs: dict[str, Any] = {}
    if transcription_provider is not None:
        extra_kwargs["transcription_provider"] = transcription_provider
    if audio_bytes_override is not None:
        extra_kwargs["audio_bytes_override"] = audio_bytes_override
    async with conversation_serialized(lock_key):
        result = await process_inbound_message(
            db,
            provider=provider,
            payload=inbound,
            channel="baileys_demo",
            authenticated_user=authenticated_user,
            conversation=conversation,
            sale_extraction_provider=sale_extraction_provider,
            financial_analysis_provider=financial_analysis_provider,
            **extra_kwargs,
        )

    return {
        "messages": provider.messages,
        "duplicate": bool(getattr(result, "duplicate", False)),
    }


@router.post("/turn")
async def receive_turn(
    request: Request,
    db: Session = Depends(get_db),
    internal_token: str | None = Header(default=None, alias="X-BizSense-Internal-Token"),
    sale_extraction_provider: SaleExtractionProvider | None = Depends(get_sale_extraction_provider),
    financial_analysis_provider: FinancialAnalysisProvider | None = Depends(
        get_financial_analysis_provider
    ),
) -> dict[str, Any]:
    settings = _authorize_internal_request(request, internal_token)

    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")
    payload = await _read_limited_json(request)
    inbound = SimulatedInboundMessage(
        from_number=payload.from_number,
        text=payload.text,
        message_type=MessageType.TEXT,
        external_message_id=payload.external_message_id,
        phone_number_id="baileys_demo",
    )
    return await _execute_turn(
        db,
        settings,
        sender=payload.from_number,
        inbound=inbound,
        sale_extraction_provider=sale_extraction_provider,
        financial_analysis_provider=financial_analysis_provider,
    )


def _validate_phone_field(value: str) -> str:
    cleaned = (value or "").strip()
    if not _PHONE_PATTERN.fullmatch(cleaned):
        raise HTTPException(status_code=422, detail="Invalid WhatsApp turn")
    return cleaned.removeprefix("+")


def _validate_message_id_field(value: str) -> str:
    cleaned = (value or "").strip()
    if not _ID_PATTERN.fullmatch(cleaned):
        raise HTTPException(status_code=422, detail="Invalid WhatsApp turn")
    return cleaned


@router.post("/audio-turn")
async def receive_audio_turn(
    request: Request,
    db: Session = Depends(get_db),
    internal_token: str | None = Header(default=None, alias="X-BizSense-Internal-Token"),
    sale_extraction_provider: SaleExtractionProvider | None = Depends(get_sale_extraction_provider),
    financial_analysis_provider: FinancialAnalysisProvider | None = Depends(
        get_financial_analysis_provider
    ),
    from_number: str = Form(...),
    external_message_id: str = Form(...),
    audio: UploadFile = File(...),
    media_duration_seconds: float | None = Form(default=None),
) -> dict[str, Any]:
    """Tour vocal Baileys : audio multipart, transcription, puis même pipeline texte.

    Le gateway télécharge le média Baileys (ogg/opus) et l'envoie ici ; la
    transcription et la compréhension restent celles du processeur commun.
    Aucune écriture financière ne se fait sans la confirmation habituelle.
    """
    settings = _authorize_internal_request(request, internal_token)
    sender = _validate_phone_field(from_number)
    message_id = _validate_message_id_field(external_message_id)
    if media_duration_seconds is not None and media_duration_seconds < 0:
        raise HTTPException(status_code=422, detail="Invalid WhatsApp turn")

    mime_type = (audio.content_type or "audio/ogg").split(";", 1)[0].strip().lower()
    # Les enregistreurs webm arrivent souvent en video/webm même sans piste
    # vidéo ; le contenu reste du audio/opus pour le fournisseur STT.
    if mime_type == "video/webm":
        mime_type = "audio/webm"
    if not mime_type.startswith("audio/"):
        # Repli par extension pour les clients qui envoient octet-stream.
        filename = (audio.filename or "").lower()
        ext_mime = next(
            (mime for ext, mime in {
                ".ogg": "audio/ogg",
                ".opus": "audio/ogg",
                ".webm": "audio/webm",
                ".mp3": "audio/mpeg",
                ".m4a": "audio/mp4",
                ".wav": "audio/wav",
            }.items() if filename.endswith(ext)),
            None,
        )
        if ext_mime is None:
            raise HTTPException(status_code=415, detail="Audio file required")
        mime_type = ext_mime

    max_bytes = int(getattr(settings, "transcription_max_bytes", 10 * 1024 * 1024) or 10 * 1024 * 1024)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await audio.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail="Audio too large")
        chunks.append(chunk)
    if total == 0:
        raise HTTPException(status_code=422, detail="Invalid WhatsApp turn")
    audio_bytes = b"".join(chunks)

    inbound = SimulatedInboundMessage(
        from_number=sender,
        text=None,
        message_type=MessageType.AUDIO,
        external_message_id=message_id,
        phone_number_id="baileys_demo",
        media_mime_type=mime_type,
        media_size_bytes=len(audio_bytes),
        media_duration_seconds=media_duration_seconds,
    )
    return await _execute_turn(
        db,
        settings,
        sender=sender,
        inbound=inbound,
        sale_extraction_provider=sale_extraction_provider,
        financial_analysis_provider=financial_analysis_provider,
        transcription_provider=get_transcription_provider(),
        audio_bytes_override=audio_bytes,
    )


@router.post("/document-turn")
async def receive_document_turn(
    request: Request,
    db: Session = Depends(get_db),
    internal_token: str | None = Header(default=None, alias="X-BizSense-Internal-Token"),
    sale_extraction_provider: SaleExtractionProvider | None = Depends(get_sale_extraction_provider),
    financial_analysis_provider: FinancialAnalysisProvider | None = Depends(
        get_financial_analysis_provider
    ),
    from_number: str = Form(...),
    external_message_id: str = Form(...),
    caption: str | None = Form(default=None),
    document: UploadFile = File(...),
) -> dict[str, Any]:
    """Tour document Baileys : texte extrait (PDF/image) puis pipeline normal.

    Le document n'écrit jamais rien par lui-même : son texte entre dans le
    cycle habituel proposition → aperçu → confirmation explicite. En cas
    d'échec d'extraction, l'utilisateur reçoit un message clair (jamais de
    silence ni de contenu inventé).
    """
    settings = _authorize_internal_request(request, internal_token)
    sender = _validate_phone_field(from_number)
    message_id = _validate_message_id_field(external_message_id)
    if caption is not None and len(caption) > 2000:
        raise HTTPException(status_code=422, detail="Invalid WhatsApp turn")

    max_bytes = 10 * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await document.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail="Document too large")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=422, detail="Invalid WhatsApp turn")

    from app.services.document_extraction import (
        DocumentExtractionError,
        extract_document_text,
    )

    mime_type = (document.content_type or "").split(";", 1)[0].strip().lower()
    try:
        extracted = extract_document_text(
            data, mime_type=mime_type, filename=document.filename or ""
        )
    except DocumentExtractionError as exc:
        provider = _make_turn_provider(settings)
        await provider.send_text(to=sender, body=exc.message)
        return {"messages": provider.messages, "duplicate": False}

    text = f"{caption.strip()}\n{extracted}" if caption and caption.strip() else extracted
    inbound = SimulatedInboundMessage(
        from_number=sender,
        text=text[:8000],
        message_type=MessageType.TEXT,
        external_message_id=message_id,
        phone_number_id="baileys_demo",
    )
    return await _execute_turn(
        db,
        settings,
        sender=sender,
        inbound=inbound,
        sale_extraction_provider=sale_extraction_provider,
        financial_analysis_provider=financial_analysis_provider,
    )


class ProactiveSweepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    force: bool = False


@router.post("/proactive-sweep")
async def receive_proactive_sweep(
    request: Request,
    db: Session = Depends(get_db),
    internal_token: str | None = Header(default=None, alias="X-BizSense-Internal-Token"),
    payload: ProactiveSweepRequest = Body(default_factory=ProactiveSweepRequest),
) -> dict[str, Any]:
    """Balayage proactif déclenché par le cron externe (Cloudflare).

    Génère les relances programmées (bilans) et les alertes consenties
    (stock faible, créances…) puis livre les notifications en attente via le
    bot connecté. Authentifié par le jeton interne dédié, comme les tours.
    ``force`` ignore l'heure de relance configurée (tests / rattrapage).
    """
    settings = _authorize_internal_request(request, internal_token)

    from app.models.intelligence import BusinessNotificationPreference
    from app.services.notification_worker import run_worker_batch
    from app.services.whatsapp_proactive_engine import (
        generate_scheduled_recaps,
        notify_whatsapp_proactive,
    )

    recaps_created = 0
    if payload.force:
        cfg = settings.model_copy(update={"whatsapp_recap_hour": 0})
        recaps_created += len(generate_scheduled_recaps(db, force=True, settings=cfg))

    alerts_created = 0
    limit = max(1, int(getattr(settings, "whatsapp_recap_max_businesses", 200) or 200))
    prefs_rows = (
        db.query(BusinessNotificationPreference)
        .filter(BusinessNotificationPreference.whatsapp_consent.is_(True))
        .limit(limit)
        .all()
    )
    for prefs in prefs_rows:
        alerts_created += len(notify_whatsapp_proactive(db, business_id=prefs.business_id))
    db.commit()

    result = run_worker_batch(db)
    recaps_created += int(result.get("recaps_created", 0) or 0)
    return {
        "ok": True,
        "recaps_created": recaps_created,
        "alerts_created": alerts_created,
        "processed": result.get("processed", 0),
        "status_counts": result.get("status_counts", {}),
    }
