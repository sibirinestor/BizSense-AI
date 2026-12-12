"""Canal vocal de l'application web.

Un tour vocal est un message audio envoyé par un commerçant connecté. Il est
transcrit par le fournisseur de transcription existant, puis remis au pipeline
conversationnel commun (``process_inbound_message``). Aucune règle métier n'est
dupliquée ici : ventes, dépenses, confirmations, stock et journaux d'audit
restent entièrement gérés par les services existants. Le modèle ne reçoit que
du texte et n'écrit jamais en base.
"""

from __future__ import annotations

import logging
import struct

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.ai.sale_extraction import SaleExtractionProvider
from app.api.deps import (
    get_current_verified_user,
    get_db,
    get_financial_analysis_provider,
    get_sale_extraction_provider,
    get_transcription_provider,
)
from app.core.channels import VOICE_CHANNEL
from app.core.config import get_settings
from app.messaging.local import LocalVoiceProvider
from app.models.enums import ConversationState, MessageStatus, MessageType
from app.models.merchant import User
from app.schemas.conversation import SimulatedInboundMessage
from app.schemas.voice import VoiceTurnMessage, VoiceTurnResponse
from app.services.authorization_service import require_business_access, resolve_business_id
from app.services.confirmation_service import get_active_pending_confirmation
from app.services.conversation_locks import conversation_serialized
from app.services.conversation_service import get_or_create_voice_conversation
from app.services.financial_analysis_provider import FinancialAnalysisProvider
from app.services.message_processor import process_inbound_message
from app.services.voice_turn_service import (
    OUTCOME_CLAIMED,
    OUTCOME_IN_PROGRESS,
    OUTCOME_REPLAY,
    claim_turn,
    complete_turn,
    is_valid_idempotency_key,
    mark_outcome_unknown,
    reject_turn,
)
from app.transcription.base import AudioTranscriptionProvider

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

_CONFIRMATION_STATES = {
    ConversationState.AWAITING_TRANSACTION_CONFIRMATION,
    ConversationState.AWAITING_SALE_CONFIRMATION,
    ConversationState.AWAITING_ACCOUNT_DECLARATION,
}
_CLARIFICATION_STATES = {
    ConversationState.AWAITING_CLARIFICATION,
    ConversationState.AWAITING_SALE_CLARIFICATION,
}

# Ce provider ne contacte aucun service : les réponses sont renvoyées dans la
# réponse HTTP, jamais « envoyées » à un tiers.
_voice_provider = LocalVoiceProvider()


def _voice_sender(user_id: str) -> str:
    """Étiquette courte du canal vocal.

    ``SimulatedInboundMessage.from_number`` est limité à 32 caractères et sert
    uniquement de destinataire de réponse. La conversation, elle, est identifiée
    explicitement : cette valeur n'entre dans aucune décision d'autorisation.
    """
    return f"web-{user_id.replace('-', '')[:24]}"


def _normalize_mime(value: str | None) -> str:
    return (value or "").split(";", 1)[0].strip().lower()


def _wav_duration_seconds(data: bytes) -> float | None:
    """Durée déduite de l'en-tête WAV (RIFF/WAVE), ou ``None`` si illisible.

    La durée est calculée depuis la taille déclarée du bloc ``data`` et le
    débit du bloc ``fmt `` (sample_rate × canaux × bits/8, repli sur
    ``byte_rate``). Un en-tête tronqué ou incomplet renvoie ``None`` : la
    validation retombe alors sur la durée déclarée par le client.
    """
    if len(data) < 44 or data[0:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    sample_rate = channels = bits_per_sample = byte_rate = 0
    data_size: int | None = None
    offset = 12
    while offset + 8 <= len(data):
        chunk_id = data[offset : offset + 4]
        (chunk_size,) = struct.unpack_from("<I", data, offset + 4)
        body_start = offset + 8
        if chunk_id == b"fmt ":
            if chunk_size < 16 or body_start + 16 > len(data):
                return None
            _fmt, channels, sample_rate, byte_rate, _block, bits_per_sample = (
                struct.unpack_from("<HHIIHH", data, body_start)
            )
        elif chunk_id == b"data":
            data_size = chunk_size
            break
        # Les blocs sont alignés sur les octets pairs.
        offset = body_start + chunk_size + (chunk_size % 2)
    if data_size is None or sample_rate <= 0 or channels <= 0 or bits_per_sample <= 0:
        return None
    bytes_per_second = byte_rate or (sample_rate * channels * bits_per_sample // 8)
    if bytes_per_second <= 0:
        return None
    return data_size / bytes_per_second


def _allowed_mime_types() -> set[str]:
    raw = get_settings().transcription_allowed_mime_types or ""
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def _error(status_code: int, detail: str, message: str, **extra) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"detail": detail, "message": message, **extra},
        headers={"Cache-Control": "no-store"},
    )


def _build_response(
    *,
    conversation,
    inbound_message,
    outbound_messages,
    duplicate: bool,
    pending,
) -> VoiceTurnResponse:
    state = conversation.state
    return VoiceTurnResponse(
        conversation_id=conversation.id,
        inbound_message_id=inbound_message.id,
        transcript=inbound_message.transcription_text,
        reply="\n\n".join(
            message.body_text for message in outbound_messages if message.body_text
        ),
        messages=[
            VoiceTurnMessage(
                id=message.id,
                direction=message.direction.value,
                message_type=message.message_type.value,
                body_text=message.body_text,
                created_at=message.created_at,
            )
            for message in outbound_messages
        ],
        state=state.value,
        requires_confirmation=state in _CONFIRMATION_STATES,
        requires_clarification=state in _CLARIFICATION_STATES,
        pending_confirmation_id=pending.id if pending is not None else None,
        duplicate=duplicate,
    )


@router.post(
    "/voice/turn",
    summary="Envoyer un tour vocal",
    response_model=VoiceTurnResponse,
    responses={
        400: {"description": "Clé d'idempotence absente ou invalide"},
        401: {"description": "Session absente ou expirée"},
        403: {"description": "Jeton CSRF invalide ou compte non vérifié"},
        404: {"description": "Commerce introuvable ou non autorisé"},
        409: {"description": "Tour déjà en cours, ou issue inconnue"},
        413: {"description": "Fichier audio trop volumineux"},
        415: {"description": "Format audio non pris en charge"},
        422: {"description": "Audio vide, trop long, ou requête invalide"},
        502: {"description": "Transcription impossible"},
        503: {"description": "Transcription non configurée"},
    },
)
async def create_voice_turn(
    audio: UploadFile | None = File(default=None, description="Fichier audio du tour"),
    business_id: str | None = Form(default=None),
    duration_ms: int | None = Form(default=None, ge=0),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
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
    """Traite un message vocal et renvoie la réponse de l'assistant.

    Le commerce est **toujours** déduit de la session authentifiée (ou d'un
    ``business_id`` explicitement autorisé). Le fichier audio n'est ni écrit sur
    disque ni journalisé : il vit uniquement en mémoire le temps du tour.
    """
    settings = get_settings()

    resolved_business_id = resolve_business_id(db, current_user, business_id)
    business = require_business_access(db, current_user, resolved_business_id)

    if not is_valid_idempotency_key(idempotency_key):
        return _error(
            status.HTTP_400_BAD_REQUEST,
            "idempotency_key_invalid",
            "En-tête Idempotency-Key requis (8 à 100 caractères : lettres, "
            "chiffres, . _ : -).",
        )

    claim = claim_turn(db, business_id=business.id, key=idempotency_key)
    if claim.outcome == OUTCOME_REPLAY:
        body = dict(claim.stored_body or {})
        body["idempotent_replay"] = True
        return JSONResponse(
            status_code=claim.stored_status_code or status.HTTP_200_OK,
            content=body,
            headers={"Cache-Control": "no-store", "X-Idempotent-Replay": "true"},
        )
    if claim.outcome == OUTCOME_IN_PROGRESS:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "detail": "turn_in_progress",
                "message": "Ce tour est déjà en cours de traitement.",
            },
            headers={
                "Cache-Control": "no-store",
                "Retry-After": str(max(1, settings.voice_turn_idempotency_lock_seconds)),
            },
        )
    if claim.outcome != OUTCOME_CLAIMED:
        # Issue inconnue : le tour a peut-être déjà écrit une opération.
        return _error(
            status.HTTP_409_CONFLICT,
            "turn_outcome_unknown",
            "L'issue de ce tour est inconnue. Vérifiez vos opérations avant de réessayer.",
        )
    record = claim.record

    # --- Validations audio : aucune écriture métier avant ce point ----------
    if audio is None:
        reject_turn(db, record, reason="audio_missing")
        return _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "audio_missing",
            "Aucun fichier audio reçu.",
        )

    media_type = _normalize_mime(audio.content_type)
    allowed = _allowed_mime_types()
    if not media_type.startswith("audio/") or (allowed and media_type not in allowed):
        reject_turn(db, record, reason="audio_unsupported_format")
        return _error(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "audio_unsupported_format",
            "Format audio non pris en charge (ogg, mp3, m4a, wav, webm).",
        )

    max_bytes = int(settings.transcription_max_bytes)
    data = await audio.read(max_bytes + 1)
    try:
        if len(data) > max_bytes:
            reject_turn(db, record, reason="audio_too_large")
            return _error(
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                "audio_too_large",
                f"Le fichier audio dépasse la taille maximale de "
                f"{max(1, max_bytes // (1024 * 1024))} Mo.",
            )
        if not data:
            reject_turn(db, record, reason="audio_empty")
            return _error(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "audio_empty",
                "Le fichier audio est vide.",
            )

        max_duration = int(settings.transcription_max_duration_seconds)
        # Preuve de durée côté serveur pour le WAV uniquement (mime wav ou
        # signature RIFF/WAVE) : l'en-tête prime sur la durée déclarée.
        # Limitation : les formats compressés (ogg/mp3/m4a/webm) ne sont pas
        # parsés ici et restent bornés par la durée déclarée par le client.
        is_wav = media_type in {"audio/wav", "audio/x-wav"} or (
            data[0:4] == b"RIFF" and data[8:12] == b"WAVE"
        )
        wav_duration = _wav_duration_seconds(data) if is_wav else None
        declared_too_long = duration_ms is not None and duration_ms > max_duration * 1000
        wav_too_long = wav_duration is not None and wav_duration > max_duration
        if declared_too_long or wav_too_long:
            reject_turn(db, record, reason="audio_too_long")
            return _error(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "audio_too_long",
                f"Le message vocal dépasse la durée maximale de {max_duration} secondes.",
            )

        if transcription_provider is None:
            reject_turn(db, record, reason="transcription_unavailable")
            return _error(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "transcription_unavailable",
                "La transcription vocale n'est pas configurée sur ce serveur.",
            )

        async with conversation_serialized(f"voice:{business.id}:{current_user.id}"):
            conversation = get_or_create_voice_conversation(
                db, business_id=business.id, user_id=current_user.id
            )
            payload = SimulatedInboundMessage(
                # Identifiant interne du canal : jamais un numéro de téléphone.
                from_number=_voice_sender(current_user.id),
                text=None,
                message_type=MessageType.AUDIO,
                media_mime_type=media_type,
                media_size_bytes=len(data),
                media_duration_seconds=(duration_ms / 1000.0) if duration_ms else None,
                # La clé sert aussi de garde anti-doublon au niveau des messages.
                external_message_id=idempotency_key,
            )

            # MEDIUM-4 (revue f25b8dd) : le pipeline pose l'état IDLE sur
            # échec de transcription même au milieu d'une clarification ;
            # on restaure l'état d'avant-tour sur ce chemin pour ne pas
            # orpheliner le contexte (le pending reste, lui, en base).
            prior_conversation_state = conversation.state
            try:
                result = await process_inbound_message(
                    db,
                    provider=_voice_provider,
                    payload=payload,
                    channel=VOICE_CHANNEL,
                    authenticated_user=current_user,
                    conversation=conversation,
                    transcription_provider=transcription_provider,
                    sale_extraction_provider=sale_extraction_provider,
                    financial_analysis_provider=financial_analysis_provider,
                    audio_bytes_override=bytes(data),
                )
            except HTTPException:
                # Le pipeline a refusé la requête (propriété, compte inactif) :
                # rien n'a été conservé, la clé reste réutilisable.
                db.rollback()
                reject_turn(db, record, reason="pipeline_rejected")
                raise
            except Exception:
                db.rollback()
                mark_outcome_unknown(db, record, reason="pipeline_error")
                logger.exception(
                    "Voice turn failed: business_id=%s conversation_id=%s",
                    business.id,
                    conversation.id,
                )
                return _error(
                    status.HTTP_500_INTERNAL_SERVER_ERROR,
                    "voice_turn_failed",
                    "Le tour vocal n'a pas pu être traité. Vérifiez vos opérations "
                    "avant de réessayer.",
                )

            pending = get_active_pending_confirmation(db, conversation.id)

            if (
                payload.message_type == MessageType.AUDIO
                and result.inbound_message.transcription_text is None
            ):
                # Le pipeline a déjà répondu avec une explication : on la renvoie
                # sans exposer l'erreur technique du fournisseur.
                conversation.state = prior_conversation_state
                reply = "\n\n".join(
                    message.body_text for message in result.outbound_messages if message.body_text
                )
                body = {
                    "detail": "transcription_failed",
                    "message": reply or "La transcription a échoué. Réessayez.",
                    "conversation_id": conversation.id,
                    "state": conversation.state.value,
                    "transcript": None,
                }
                # REG-M22 : échec provider AVANT toute écriture financière
                # (aucune transcription, aucune opération ; l'état de
                # conversation est restauré juste au-dessus). Ne pas mémoriser le 502
                # comme un tour complété 24 h : la clé redevient réutilisable
                # (reject_turn), le rejeu reprend le message non PROCESSED.
                # Le pipeline a marqué ce message entrant PROCESSED malgré
                # l'absence de transcription : le ramener à FAILED permet au
                # rejeu avec la même clé de reprendre le traitement au lieu
                # d'être ignoré comme doublon. Aucune écriture métier n'a eu
                # lieu à ce stade (transcription_text is None).
                result.inbound_message.status = MessageStatus.FAILED
                db.commit()
                reject_turn(db, record, reason="transcription_failed")
                return JSONResponse(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    content=body,
                    headers={"Cache-Control": "no-store"},
                )

            response = _build_response(
                conversation=conversation,
                inbound_message=result.inbound_message,
                outbound_messages=result.outbound_messages,
                duplicate=result.duplicate,
                pending=pending,
            )
            body = response.model_dump(mode="json")
            complete_turn(db, record, status_code=status.HTTP_200_OK, body=body)
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content=body,
                headers={"Cache-Control": "no-store"},
            )

    finally:
        # Aucune copie du fichier n'est conservée : la mémoire est libérée dès
        # la fin du tour, quel que soit le chemin de sortie.
        data = b""
