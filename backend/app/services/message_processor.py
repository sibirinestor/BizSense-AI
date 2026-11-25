import ipaddress
import json
import logging
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from sqlalchemy.orm import Session

from app.ai.message_rewriter import build_message_rewriter, may_contain_amount
from app.ai.sale_extraction import (
    SaleExtractionError,
    SaleExtractionInvalidResponse,
    SaleExtractionProvider,
    SaleExtractionUnavailable,
    looks_like_sale_description,
)
from app.core.config import get_settings
from app.messaging.base import MessagingProvider
from app.models.conversation import Conversation, Message
from app.models.enums import ConversationState, MessageStatus, MessageType
from app.schemas.conversation import SimulatedInboundMessage
from app.schemas.transaction import PendingConfirmationPayload
from app.services.confirmation_service import (
    apply_correction,
    build_preview_message,
    cancel_pending,
    confirm_pending,
    create_pending_confirmation,
    get_active_pending_confirmation,
    load_payload,
)
from app.services.conversation_service import (
    get_message_by_external_id,
    get_or_create_conversation,
    get_or_create_merchant,
    mark_inbound_processed,
    persist_inbound_message,
    persist_outbound_message,
    set_conversation_state,
)
from app.services.sale_conversation_service import (
    SALE_PENDING_KIND,
    handle_sale_clarification,
    handle_sale_confirmation,
    handle_sale_correction,
    start_sale_draft,
)
from app.services.assistant_insights import (
    answer_balance_declaration,
    answer_business_question,
    answer_business_question_with_ai,
)
from app.services.transaction_extraction import (
    get_transaction_extractor,
    looks_like_new_transaction,
)
from app.transcription.base import AudioTranscriptionProvider, TranscriptionError

logger = logging.getLogger(__name__)

WELCOME_MESSAGE = (
    "Bonjour 👋 Bienvenue chez BizSense AI.\n\n"
    "Je suis là pour t'aider à suivre ton argent, tes ventes, tes dépenses et les crédits de tes clients.\n\n"
    "Tu peux m'écrire normalement, par exemple :\n\n"
    "• J'ai vendu 25 000 aujourd'hui.\n"
    "• J'ai payé 3 000 pour le transport.\n"
    "• Kossi me doit 10 000.\n"
    "• Combien ai-je dépensé cette semaine ?\n\n"
    "Qu'est-ce qu'on enregistre aujourd'hui ?"
)

CONFIRMATION_NO_PENDING = (
    "Je n'ai aucune opération en attente de confirmation pour le moment. "
    "Tu peux m'envoyer une vente, une dépense ou une question sur ton commerce."
)

UNSUPPORTED_AUDIO_MESSAGE = (
    "J'ai bien reçu ton message vocal, mais la transcription vocale n'est pas encore configurée. "
    "Pour l'instant, écris-moi ton message en texte et je t'aiderai."
)

SALE_PENDING_EXPIRED_MESSAGE = (
    "Ces informations de vente ont expiré et rien n'a été enregistré. "
    "Renvoie la vente pour recommencer."
)
SALE_AI_UNAVAILABLE_MESSAGE = (
    "Le service de compréhension des ventes est momentanément indisponible. "
    "Rien n'a été enregistré. Réessaie dans un instant ou envoie la vente par écrit."
)
SALE_AI_INVALID_MESSAGE = (
    "Je n'ai pas réussi à comprendre cette vente. Rien n'a été enregistré. "
    "Reformule en précisant le produit, la quantité et le prix."
)

FALLBACK_MESSAGE = (
    "Je n'ai pas compris ce message. Je peux enregistrer une vente, une dépense, "
    "un crédit, un remboursement ou un transfert, puis te montrer un aperçu avant "
    "toute écriture. Par exemple : « J'ai vendu 25 000 en cash » ou "
    "« Combien ai-je vendu cette semaine ? »."
)

_GREETING_ONLY_RE = re.compile(
    r"^\s*(bonjour|salut|bonsoir|hello|coucou|merci|ok|d'accord|"
    r"comment (?:ca|ça) va)[\s!.,?]*$",
    re.IGNORECASE,
)


def _should_process_after_welcome(text: str, payload: SimulatedInboundMessage) -> bool:
    if payload.message_type == MessageType.AUDIO:
        return True
    if not text:
        return False
    return not bool(_GREETING_ONLY_RE.fullmatch(text))


@dataclass
class ProcessingResult:
    conversation: Conversation
    inbound_message: Message
    outbound_messages: list[Message]
    duplicate: bool = False


def _normalize_text(text: str | None) -> str:
    return (text or "").strip()


def _is_first_contact(db: Session, conversation: Conversation, inbound_message: Message) -> bool:
    from sqlalchemy import select
    from app.models.enums import MessageDirection as MD

    outbound_exists = db.execute(
        select(Message.id).where(
            Message.conversation_id == conversation.id,
            Message.direction == MD.OUTBOUND,
        )
    ).first()
    return outbound_exists is None


async def _reply(db: Session, provider: MessagingProvider, conversation: Conversation, to: str, body: str) -> Message:
    send_result = await provider.send_text(to=to, body=body)
    return persist_outbound_message(
        db,
        conversation=conversation,
        body_text=body,
        message_type=MessageType.TEXT,
        status=MessageStatus.SENT,
        external_message_id=send_result.get("external_message_id"),
        raw_payload=json.dumps(send_result, ensure_ascii=False),
    )


_NAME_ANSWER_RE = re.compile(r"[A-Za-zÀ-ÿ'’\-]+(?:\s+[A-Za-zÀ-ÿ'’\-]+){0,2}")
_PAYMENT_OR_TYPE_WORDS_RE = re.compile(
    r"\b(cash|espece|especes|liquide|momo|mobile|money|flooz|tmoney|wave|orange|transfert|depense|vente|credit)\b"
)


def _merge_clarification_answer(source_text: str, answer: str, payload: PendingConfirmationPayload) -> str:
    """Merge a short answer into the original message without losing its context."""
    asks_customer = any(
        op.needs_clarification
        and op.clarification_question
        and "client" in op.clarification_question.lower()
        for op in payload.operations
    )
    clean = answer.strip()
    if (
        asks_customer
        and clean
        and _NAME_ANSWER_RE.fullmatch(clean)
        and not re.search(r"\d", clean)
        and not _PAYMENT_OR_TYPE_WORDS_RE.search(clean.lower())
    ):
        return f"{source_text}. Précision: pour le client {clean}".strip()
    return f"{source_text}. Précision: {clean}".strip()


def _is_confirmation(text: str) -> bool:
    return text.strip().lower() in {"1", "confirmer", "confirm", "oui", "ok"}


def _is_correction(text: str) -> bool:
    return text.strip().lower() in {"2", "modifier", "modifie"}


def _is_cancellation(text: str) -> bool:
    return text.strip().lower() in {"3", "annuler", "cancel", "non"}


async def _handle_awaiting_confirmation(
    db: Session, provider: MessagingProvider, conversation: Conversation, wa_id: str, text: str
) -> tuple[list[Message], ConversationState]:
    pending = get_active_pending_confirmation(db, conversation.id)
    if pending is None:
        msg = await _reply(db, provider, conversation, wa_id, CONFIRMATION_NO_PENDING)
        return [msg], ConversationState.IDLE

    if _is_confirmation(text):
        result = confirm_pending(db, pending=pending)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state

    if _is_correction(text):
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "D'accord. Dis-moi ce qu'il faut modifier (ex: \"montant 3000\", \"catégorie transport\", \"type dépense\", \"moyen cash\").",
        )
        return [msg], ConversationState.AWAITING_TRANSACTION_CORRECTION

    if _is_cancellation(text):
        result = cancel_pending(db, pending=pending)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state

    # If the user sent a new financial-looking message while a confirmation is pending,
    # do not create a parallel pending operation silently. Ask them to resolve current first.
    looks_like_new_operation = bool(re.search(r"\d", text)) and bool(
        re.search(r"\b(vente|vendu|depense|dépense|payer|payé|achat|stock|fournisseur|rembourse|credit|crédit|transfert|retrait|solde|fcfa|f)\b", text.lower())
    )
    if looks_like_new_operation:
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "J'ai déjà une opération en attente de confirmation. Réponds d'abord par 1 (confirmer), 2 (modifier) ou 3 (annuler), puis envoie la nouvelle opération.",
        )
        return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION

    msg = await _reply(
        db,
        provider,
        conversation,
        wa_id,
        "Je n'ai pas compris ta réponse. Réponds avec 1 pour confirmer, 2 pour modifier, ou 3 pour annuler.",
    )
    return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION


async def _handle_correction(
    db: Session, provider: MessagingProvider, conversation: Conversation, wa_id: str, text: str
) -> tuple[list[Message], ConversationState]:
    pending = get_active_pending_confirmation(db, conversation.id)
    if pending is None:
        msg = await _reply(db, provider, conversation, wa_id, CONFIRMATION_NO_PENDING)
        return [msg], ConversationState.IDLE

    if _is_cancellation(text):
        result = cancel_pending(db, pending=pending)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state

    if _is_confirmation(text):
        result = confirm_pending(db, pending=pending)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state

    result = apply_correction(db, pending=pending, text=text)
    msg = await _reply(db, provider, conversation, wa_id, result.message)
    return [msg], result.new_state


async def _handle_clarification(
    db: Session, provider: MessagingProvider, conversation: Conversation, wa_id: str, text: str, inbound: Message
) -> tuple[list[Message], ConversationState]:
    pending = get_active_pending_confirmation(db, conversation.id)
    if pending is not None:
        if _is_cancellation(text):
            result = cancel_pending(db, pending=pending)
            msg = await _reply(db, provider, conversation, wa_id, result.message)
            return [msg], result.new_state
        if _is_confirmation(text):
            msg = await _reply(
                db,
                provider,
                conversation,
                wa_id,
                "Je ne peux pas confirmer tant que les informations manquantes ne sont pas précisées.",
            )
            return [msg], ConversationState.AWAITING_CLARIFICATION
        if _is_correction(text):
            msg = await _reply(
                db,
                provider,
                conversation,
                wa_id,
                "Précise simplement l'information manquante (par exemple: cash, mobile money, nom du client).",
            )
            return [msg], ConversationState.AWAITING_CLARIFICATION

    settings = get_settings()
    extractor = get_transaction_extractor(settings.default_timezone)

    merged_text = text
    if pending is not None:
        # Une nouvelle opération complète abandonne la clarification précédente
        # au lieu d'être fusionnée avec elle (ce qui produisait des montants ambigus).
        if looks_like_new_transaction(text):
            cancel_pending(db, pending=pending)
            merged_text = text
        else:
            try:
                payload = load_payload(pending)
                source_text = payload.source_text or ""
                merged_text = _merge_clarification_answer(source_text, text, payload)
            except Exception:
                merged_text = text
            cancel_pending(db, pending=pending)

    extraction = extractor.extract(merged_text)
    return await _handle_extraction_result(db, provider, conversation, wa_id, extraction, inbound)


async def _handle_new_sale_attempt(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    text: str,
    inbound: Message,
    sale_extraction_provider: SaleExtractionProvider | None,
) -> tuple[list[Message], ConversationState] | None:
    """Try the conversational sale draft. Returns None when this is not a sale."""

    if sale_extraction_provider is None or not looks_like_sale_description(text):
        return None

    try:
        extraction = await sale_extraction_provider.extract_sale(text)
    except SaleExtractionUnavailable:
        logger.warning("Sale extraction provider unavailable")
        msg = await _reply(db, provider, conversation, wa_id, SALE_AI_UNAVAILABLE_MESSAGE)
        return [msg], ConversationState.IDLE
    except SaleExtractionInvalidResponse:
        logger.warning("Sale extraction provider returned an invalid payload")
        msg = await _reply(db, provider, conversation, wa_id, SALE_AI_INVALID_MESSAGE)
        return [msg], ConversationState.IDLE
    except SaleExtractionError:
        logger.warning("Sale extraction failed")
        msg = await _reply(db, provider, conversation, wa_id, SALE_AI_UNAVAILABLE_MESSAGE)
        return [msg], ConversationState.IDLE

    if not extraction.is_sale or not extraction.lines:
        return None

    result = start_sale_draft(
        db,
        business_id=conversation.business_id,
        conversation_id=conversation.id,
        source_message_id=inbound.id,
        source_text=text,
        extraction=extraction,
    )
    msg = await _reply(db, provider, conversation, wa_id, result.message)
    return [msg], result.new_state


async def _handle_extraction_result(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    extraction,
    inbound: Message,
) -> tuple[list[Message], ConversationState]:
    if extraction.needs_clarification and extraction.operations:
        payload = PendingConfirmationPayload(
            source_message_id=inbound.id,
            source_text=extraction.original_text,
            operations=extraction.operations,
        )
        pending = create_pending_confirmation(db, business_id=conversation.business_id, conversation_id=conversation.id, payload=payload)
        # Keep it pending but in clarification state; we don't want confirm to write ambiguous data.
        question = extraction.clarification_question or "Peux-tu préciser les informations manquantes ?"
        msg = await _reply(db, provider, conversation, wa_id, question)
        return [msg], ConversationState.AWAITING_CLARIFICATION

    if extraction.needs_clarification and not extraction.operations:
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            extraction.clarification_question or "Peux-tu préciser le montant en FCFA et le type d'opération ?",
        )
        return [msg], ConversationState.AWAITING_CLARIFICATION

    if not extraction.success or not extraction.operations:
        # Non-financial or not understood: fallback.
        if "non_financial_message" in extraction.errors:
            msg = await _reply(db, provider, conversation, wa_id, FALLBACK_MESSAGE)
            return [msg], ConversationState.IDLE
        msg = await _reply(db, provider, conversation, wa_id, FALLBACK_MESSAGE)
        return [msg], ConversationState.IDLE

    payload = PendingConfirmationPayload(
        source_message_id=inbound.id,
        source_text=extraction.original_text,
        operations=extraction.operations,
    )
    pending = create_pending_confirmation(db, business_id=conversation.business_id, conversation_id=conversation.id, payload=payload)
    preview = build_preview_message(payload)
    pending.confirmation_prompt = preview
    db.flush()
    msg = await _reply(db, provider, conversation, wa_id, preview)
    return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION



AUDIO_TRANSCRIPTION_UNAVAILABLE_MESSAGE = (
    "J'ai bien reçu ton message vocal, mais la transcription vocale n'est pas disponible pour le moment. "
    "Tu peux m'envoyer ton opération par écrit ?"
)
AUDIO_TRANSCRIPTION_EMPTY_MESSAGE = (
    "Je n'ai pas pu comprendre ton message vocal. Peux-tu le renvoyer plus clairement, ou m'écrire ton opération ?"
)
AUDIO_TRANSCRIPTION_ERROR_MESSAGE = (
    "Je n'ai pas réussi à transcrire ton message vocal. Peux-tu réessayer ou m'envoyer ton opération par écrit ?"
)


def _allowed_audio_mime_types() -> set[str]:
    settings = get_settings()
    raw = settings.transcription_allowed_mime_types or ""
    return {m.strip().lower() for m in raw.split(",") if m.strip()}


def _normalize_mime_type(value: str | None) -> str:
    """Retire les paramètres de codec (ex. Meta : ``audio/ogg; codecs=opus``)."""
    return (value or "").split(";", 1)[0].strip().lower()


def _validate_audio_payload(payload: SimulatedInboundMessage) -> str | None:
    settings = get_settings()
    mime = _normalize_mime_type(payload.media_mime_type)
    allowed = _allowed_audio_mime_types()
    if mime and allowed and mime not in allowed:
        return "Ce format audio n'est pas pris en charge. Envoie un message vocal dans un format audio courant (ogg, mp3, m4a, wav, webm)."
    if payload.media_size_bytes is not None and payload.media_size_bytes > settings.transcription_max_bytes:
        max_mb = max(1, settings.transcription_max_bytes // (1024 * 1024))
        return f"Ton fichier audio est trop volumineux. La taille maximale est de {max_mb} Mo."
    if payload.media_duration_seconds is not None and payload.media_duration_seconds > settings.transcription_max_duration_seconds:
        return f"Ton message vocal est trop long. La durée maximale est de {settings.transcription_max_duration_seconds} secondes."
    return None


def _is_disallowed_media_ip(ip: ipaddress._BaseAddress) -> bool:
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _validate_media_url(url: str) -> str:
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise ValueError("unsupported_audio_source")
    if not parts.hostname:
        raise ValueError("unsupported_audio_source")
    if parts.username or parts.password:
        raise ValueError("unsupported_audio_source")

    host = parts.hostname.lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("unsupported_audio_source")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and _is_disallowed_media_ip(ip):
        raise ValueError("unsupported_audio_source")

    port = parts.port or (443 if scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("unsupported_audio_source") from exc
    if not infos:
        raise ValueError("unsupported_audio_source")
    for info in infos:
        sockaddr = info[4]
        resolved_ip = ipaddress.ip_address(sockaddr[0])
        if _is_disallowed_media_ip(resolved_ip):
            raise ValueError("unsupported_audio_source")
    return url


async def _get_audio_bytes(payload: SimulatedInboundMessage, provider: AudioTranscriptionProvider) -> bytes:
    # For simulated provider, allow placeholder bytes when no real audio source is provided.
    if getattr(provider, "name", "") == "simulated" and not payload.media_url:
        # Use a small placeholder; simulated provider does not decode audio.
        return b"SIMULATED_AUDIO"

    if not payload.media_url:
        raise ValueError("missing_audio_source")

    settings = get_settings()
    url = payload.media_url
    max_bytes = settings.transcription_max_bytes
    max_redirects = 3

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
        current_url = url
        for _ in range(max_redirects + 1):
            current_url = _validate_media_url(current_url)
            resp = await client.get(current_url)
            if resp.is_redirect:
                location = resp.headers.get("location")
                if not location:
                    raise ValueError("unsupported_audio_source")
                current_url = urljoin(str(resp.url), location)
                continue

            resp.raise_for_status()
            content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            allowed_types = _allowed_audio_mime_types()
            if content_type and allowed_types and content_type not in allowed_types and content_type != "application/octet-stream":
                raise ValueError("unsupported_audio_content_type")

            # Best-effort: vérifier l'IP réellement connectée quand le transport
            # l'expose, pour réduire l'écart entre validation DNS et connexion.
            extensions = getattr(resp, "extensions", None) or {}
            stream = extensions.get("network_stream") if isinstance(extensions, dict) else None
            peer = None
            if stream is not None:
                try:
                    peer = stream.get_extra_info("server_addr")
                except Exception:
                    peer = None
            if peer:
                raw_peer = peer[0] if isinstance(peer, (tuple, list)) else peer
                try:
                    peer_ip = ipaddress.ip_address(raw_peer)
                except ValueError:
                    peer_ip = None
                if peer_ip is not None and _is_disallowed_media_ip(peer_ip):
                    raise ValueError("unsupported_audio_source")

            content_length = resp.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > max_bytes:
                        raise ValueError("audio_too_large")
                except ValueError as exc:
                    if str(exc) == "audio_too_large":
                        raise
                    # invalid content-length: fall through to streamed size check

            content = bytearray()
            async for chunk in resp.aiter_bytes():
                content.extend(chunk)
                if len(content) > max_bytes:
                    raise ValueError("audio_too_large")
            return bytes(content)

    raise ValueError("unsupported_audio_source")


async def _transcribe_audio_message(
    payload: SimulatedInboundMessage,
    transcription_provider: AudioTranscriptionProvider | None,
    *,
    audio_bytes_override: bytes | None = None,
) -> tuple[str | None, str | None]:
    """Returns (transcribed_text, error_message_for_user)."""
    if transcription_provider is None:
        return None, UNSUPPORTED_AUDIO_MESSAGE

    validation_error = _validate_audio_payload(payload)
    if validation_error:
        return None, validation_error

    try:
        if audio_bytes_override is not None:
            max_bytes = get_settings().transcription_max_bytes
            if len(audio_bytes_override) > max_bytes:
                raise ValueError("audio_too_large")
            audio_bytes = audio_bytes_override
        else:
            audio_bytes = await _get_audio_bytes(payload, transcription_provider)
    except ValueError as e:
        if str(e) == "audio_too_large":
            settings = get_settings()
            max_mb = max(1, settings.transcription_max_bytes // (1024 * 1024))
            return None, f"Ton fichier audio est trop volumineux. La taille maximale est de {max_mb} Mo."
        return None, AUDIO_TRANSCRIPTION_ERROR_MESSAGE
    except httpx.HTTPError:
        return None, AUDIO_TRANSCRIPTION_ERROR_MESSAGE

    try:
        result = await transcription_provider.transcribe(
            audio_bytes=audio_bytes,
            mime_type=payload.media_mime_type,
            filename=payload.media_id or "audio",
            language="fr",
        )
    except TranscriptionError:
        return None, AUDIO_TRANSCRIPTION_ERROR_MESSAGE
    except Exception:
        return None, AUDIO_TRANSCRIPTION_ERROR_MESSAGE

    text = (result.text or "").strip()
    if not text:
        return None, AUDIO_TRANSCRIPTION_EMPTY_MESSAGE
    return text, None


async def _handle_turn(
    db: Session,
    *,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    text: str,
    inbound: Message,
    sale_extraction_provider: SaleExtractionProvider | None,
    financial_analysis_provider=None,
) -> tuple[list[Message], ConversationState]:
    previous_state = conversation.state
    active_pending = get_active_pending_confirmation(db, conversation.id)
    sale_pending = active_pending is not None and active_pending.kind == SALE_PENDING_KIND
    sale_states = {
        ConversationState.AWAITING_SALE_CLARIFICATION,
        ConversationState.AWAITING_SALE_CONFIRMATION,
        ConversationState.AWAITING_SALE_CORRECTION,
    }

    if active_pending is None and previous_state in sale_states:
        # Never let an old "1" confirm an expired or cancelled sale.
        msg = await _reply(db, provider, conversation, wa_id, SALE_PENDING_EXPIRED_MESSAGE)
        return [msg], ConversationState.IDLE

    if previous_state in sale_states and not sale_pending:
        previous_state = ConversationState.IDLE
        set_conversation_state(db, conversation, ConversationState.IDLE)
    if active_pending is None and previous_state in {
        ConversationState.AWAITING_TRANSACTION_CONFIRMATION,
        ConversationState.AWAITING_TRANSACTION_CORRECTION,
        ConversationState.AWAITING_CLARIFICATION,
    }:
        previous_state = ConversationState.IDLE
        set_conversation_state(db, conversation, ConversationState.IDLE)

    # Mark processing state transiently for observability; final state is set below.
    set_conversation_state(db, conversation, ConversationState.PROCESSING_MESSAGE)
    db.flush()

    if previous_state == ConversationState.AWAITING_SALE_CONFIRMATION and sale_pending:
        result = handle_sale_confirmation(db, pending=active_pending, text=text)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state
    if previous_state == ConversationState.AWAITING_SALE_CORRECTION and sale_pending:
        result = handle_sale_correction(db, pending=active_pending, text=text)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state
    if previous_state == ConversationState.AWAITING_SALE_CLARIFICATION and sale_pending:
        result = handle_sale_clarification(db, pending=active_pending, text=text)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state
    if previous_state == ConversationState.AWAITING_TRANSACTION_CONFIRMATION and active_pending is not None:
        return await _handle_awaiting_confirmation(db, provider, conversation, wa_id, text)
    if previous_state == ConversationState.AWAITING_TRANSACTION_CORRECTION and active_pending is not None:
        return await _handle_correction(db, provider, conversation, wa_id, text)
    if previous_state == ConversationState.AWAITING_CLARIFICATION and active_pending is not None:
        return await _handle_clarification(db, provider, conversation, wa_id, text, inbound)

    # Une déclaration de solde est un acte de rapprochement, jamais une dépense.
    declaration_answer = answer_balance_declaration(
        db, business_id=conversation.business_id, text=text
    )
    if declaration_answer:
        msg = await _reply(db, provider, conversation, wa_id, declaration_answer)
        return [msg], ConversationState.IDLE

    # Les questions d'interprétation utilisent Rodium si configuré. La réponse
    # factuelle déterministe reste la base ; aucun montant n'est accepté sans
    # référence backend.
    ai_answer = await answer_business_question_with_ai(
        db,
        business_id=conversation.business_id,
        text=text,
        provider=financial_analysis_provider,
    )
    if ai_answer:
        msg = await _reply(db, provider, conversation, wa_id, ai_answer)
        return [msg], ConversationState.IDLE

    # Les questions de consultation sont répondues avec les chiffres backend,
    # avant toute tentative d'extraction financière (sinon « Combien ai-je
    # vendu ? » serait pris pour une opération).
    answer = answer_business_question(db, business_id=conversation.business_id, text=text)
    if answer:
        msg = await _reply(db, provider, conversation, wa_id, answer)
        return [msg], ConversationState.IDLE

    sale_outcome = await _handle_new_sale_attempt(
        db,
        provider,
        conversation,
        wa_id,
        text,
        inbound,
        sale_extraction_provider,
    )
    if sale_outcome is not None:
        return sale_outcome

    settings = get_settings()
    extractor = get_transaction_extractor(settings.default_timezone)
    extraction = extractor.extract(text)
    # Aucune opération trouvée par les règles : l'IA peut reformuler le message,
    # puis les mêmes règles (et la confirmation) s'appliquent à la reformulation.
    if not extraction.operations and may_contain_amount(text):
        rewriter = build_message_rewriter(settings)
        rewritten = await rewriter.rewrite(text) if rewriter is not None else None
        if rewritten:
            candidate = extractor.extract(rewritten)
            if candidate.operations:
                extraction = candidate
    return await _handle_extraction_result(db, provider, conversation, wa_id, extraction, inbound)


async def process_inbound_message(
    db: Session,
    *,
    provider: MessagingProvider,
    payload: SimulatedInboundMessage,
    channel: str = "whatsapp",
    authenticated_user=None,
    transcription_provider: AudioTranscriptionProvider | None = None,
    sale_extraction_provider: SaleExtractionProvider | None = None,
    financial_analysis_provider=None,
    audio_bytes_override: bytes | None = None,
) -> ProcessingResult:
    wa_id = payload.from_number.strip()
    if authenticated_user is not None:
        from fastapi import HTTPException, status
        from sqlalchemy import select
        from app.models.merchant import Business, WhatsAppIdentity
        from app.services.authorization_service import get_user_business_ids

        identity_stmt = select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == wa_id)
        if payload.phone_number_id:
            identity_stmt = identity_stmt.where(
                WhatsAppIdentity.phone_number_id == payload.phone_number_id
            )
        else:
            identity_stmt = identity_stmt.order_by(WhatsAppIdentity.created_at.desc())
        identity = db.execute(identity_stmt).scalars().first()
        if identity is not None:
            business = db.get(Business, identity.business_id)
            if business is None or business.owner_user_id != authenticated_user.id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
        else:
            business_ids = get_user_business_ids(db, authenticated_user)
            if business_ids:
                business = db.get(Business, business_ids[0])
            else:
                business = Business(
                    owner_user_id=authenticated_user.id,
                    name=f"Commerce de {authenticated_user.display_name}" if authenticated_user.display_name else "Mon commerce",
                )
                db.add(business)
                db.flush()
            identity = WhatsAppIdentity(
                user_id=authenticated_user.id,
                business_id=business.id,
                wa_id=wa_id,
                phone_number_id=payload.phone_number_id,
                display_phone_number=wa_id,
                is_primary=True,
            )
            db.add(identity)
            db.flush()
        _user, _identity = authenticated_user, identity
    else:
        _user, business, _identity = get_or_create_merchant(
            db,
            wa_id=wa_id,
            display_phone_number=wa_id,
            sender_name=payload.sender_name,
            phone_number_id=payload.phone_number_id,
        )
    conversation, _created = get_or_create_conversation(
        db, business=business, channel=channel, channel_user_id=wa_id
    )

    existing = get_message_by_external_id(db, conversation_id=conversation.id, external_message_id=payload.external_message_id)
    if existing is not None:
        logger.info("Duplicate inbound message ignored: %s", payload.external_message_id)
        return ProcessingResult(conversation=conversation, inbound_message=existing, outbound_messages=[], duplicate=True)

    raw_payload = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False)
    inbound = persist_inbound_message(
        db,
        conversation=conversation,
        body_text=payload.text,
        message_type=payload.message_type,
        external_message_id=payload.external_message_id,
        media_id=payload.media_id,
        media_mime_type=payload.media_mime_type,
        raw_payload=raw_payload,
    )

    outbound_messages: list[Message] = []
    text = _normalize_text(payload.text)
    new_state = ConversationState.IDLE

    try:
        first_contact = _is_first_contact(db, conversation, inbound)
        if first_contact:
            welcome = await _reply(db, provider, conversation, wa_id, WELCOME_MESSAGE)
            outbound_messages.append(welcome)

        should_process = (not first_contact) or _should_process_after_welcome(text, payload)

        audio_error: str | None = None
        if should_process:
            # Audio: transcribe, then reuse the normal text pipeline. Never record before confirmation.
            if payload.message_type == MessageType.AUDIO:
                transcribed_text, audio_error = await _transcribe_audio_message(
                    payload,
                    transcription_provider,
                    audio_bytes_override=audio_bytes_override,
                )
                if audio_error:
                    reply = await _reply(db, provider, conversation, wa_id, audio_error)
                    outbound_messages.append(reply)
                else:
                    inbound.transcription_text = transcribed_text
                    text = _normalize_text(transcribed_text)
                    db.flush()
            if not (payload.message_type == MessageType.AUDIO and audio_error is not None):
                turn_messages, new_state = await _handle_turn(
                    db,
                    provider=provider,
                    conversation=conversation,
                    wa_id=wa_id,
                    text=text,
                    inbound=inbound,
                    sale_extraction_provider=sale_extraction_provider,
                    financial_analysis_provider=financial_analysis_provider,
                )
                outbound_messages.extend(turn_messages)

        mark_inbound_processed(db, inbound)
        set_conversation_state(db, conversation, new_state)
        db.commit()

        db.refresh(conversation)
        db.refresh(inbound)
        for msg in outbound_messages:
            db.refresh(msg)
        return ProcessingResult(conversation=conversation, inbound_message=inbound, outbound_messages=outbound_messages)

    except Exception:
        db.rollback()
        logger.exception("Failed to process inbound message")
        raise
