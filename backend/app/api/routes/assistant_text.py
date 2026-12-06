from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_verified_user,
    get_db,
    get_financial_analysis_provider,
    get_sale_extraction_provider,
    get_transcription_provider,
)
from app.core.channels import WEB_TEXT_CHANNEL
from app.models.enums import ConversationState, MessageType
from app.models.merchant import User
from app.schemas.conversation import SimulatedInboundMessage
from app.schemas.extraction import TextTurnRequest, TextTurnResponse
from app.services.authorization_service import require_business_access, resolve_business_id
from app.services.confirmation_service import get_active_pending_confirmation
from app.services.conversation_locks import conversation_serialized
from app.services.conversation_service import get_or_create_web_text_conversation
from app.services.message_processor import process_inbound_message

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


def _build_extraction(
    *,
    pending,
    text: str,
    channel: str,
) -> dict[str, Any] | None:
    if pending is None:
        return None
    try:
        payload = json.loads(pending.payload or "{}")
    except (TypeError, ValueError):
        payload = {}
    kind = pending.kind
    sale_date = None
    payment_method = None
    customer_name = None
    if kind == "sale_preview":
        target_form = "sale_review"
        operations = payload.get("lines") or []
        intent = "record_sale"
        # La date et le moyen de paiement vivent au niveau de l'aperçu de vente,
        # pas dans chaque ligne. Les exposer évite que le formulaire les
        # remplace par la date du jour ou par « espèces ».
        sale_date = payload.get("sale_date")
        payment_method = payload.get("payment_method")
        customer_name = payload.get("customer_name")
    else:
        target_form = "transaction_modal"
        operations = payload.get("operations") or []
        intent = "record_transaction"
    missing_fields = []
    for op in operations:
        if isinstance(op, dict):
            for key, value in op.items():
                if value is None and key in {"amount", "customer_name", "supplier_name", "source_account", "destination_account"}:
                    missing_fields.append(f"{key}:{op.get('operation_index', '?')}")
    return {
        "extraction_id": pending.id,
        "source_text": text,
        "channel": channel,
        "intent": intent,
        "operations": operations,
        "target_form": target_form,
        "sale_date": sale_date,
        "payment_method": payment_method,
        "customer_name": customer_name,
        "missing_fields": missing_fields,
        "ambiguities": [],
        "contradictions": [],
        "calculated_values": {},
        "field_traces": {},
        "requires_clarification": pending.status != "pending",
        "clarification_question": None,
        "requires_confirmation": True,
        "draft_status": "ready_for_confirmation",
        "confidence": 1.0,
        "created_at": pending.created_at.isoformat() if getattr(pending, "created_at", None) else None,
        "expires_at": pending.expires_at.isoformat() if getattr(pending, "expires_at", None) else None,
    }


@router.post(
    "/text/turn",
    response_model=TextTurnResponse,
    responses={
        400: {"description": "Requête invalide"},
        401: {"description": "Session absente ou expirée"},
        403: {"description": "Commerce non autorisé"},
    },
)
async def create_text_turn(
    request: TextTurnRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
    sale_extraction_provider=Depends(get_sale_extraction_provider),
    financial_analysis_provider=Depends(get_financial_analysis_provider),
):
    from app.schemas.extraction import TextTurnRequest as _TTR

    # FastAPI has already validated the body; this guard keeps the route explicit.
    if not request.text.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="empty_text")

    key = idempotency_key or f"text-{uuid.uuid4()}"
    if len(key) < 8 or len(key) > 100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="idempotency_key_invalid")

    resolved_business_id = resolve_business_id(db, current_user, request.business_id)
    business = require_business_access(db, current_user, resolved_business_id)

    async with conversation_serialized(f"text:{business.id}:{current_user.id}"):
        conversation = get_or_create_web_text_conversation(db, business_id=business.id, user_id=current_user.id)
        payload = SimulatedInboundMessage(
            from_number=f"web-{current_user.id.replace('-', '')[:24]}",
            text=request.text.strip(),
            message_type=MessageType.TEXT,
            external_message_id=key,
        )
        result = await process_inbound_message(
            db,
            provider=__import__("app.messaging.local", fromlist=["LocalVoiceProvider"]).LocalVoiceProvider(),
            payload=payload,
            channel=WEB_TEXT_CHANNEL,
            authenticated_user=current_user,
            conversation=conversation,
            sale_extraction_provider=sale_extraction_provider,
            financial_analysis_provider=financial_analysis_provider,
        )
        pending = get_active_pending_confirmation(db, conversation.id)
        reply = "\n\n".join(m.body_text for m in result.outbound_messages if m.body_text)
        extraction = _build_extraction(pending=pending, text=request.text.strip(), channel=WEB_TEXT_CHANNEL)
        response = TextTurnResponse(
            conversation_id=conversation.id,
            reply=reply,
            state=conversation.state.value,
            pending_confirmation_id=pending.id if pending is not None else None,
            pending_kind=pending.kind if pending is not None else None,
            requires_confirmation=conversation.state in {
                ConversationState.AWAITING_TRANSACTION_CONFIRMATION,
                ConversationState.AWAITING_SALE_CONFIRMATION,
            },
            requires_clarification=conversation.state in {
                ConversationState.AWAITING_CLARIFICATION,
                ConversationState.AWAITING_SALE_CLARIFICATION,
            },
            extraction=extraction,
        )
        return JSONResponse(status_code=status.HTTP_200_OK, content=response.model_dump(mode="json"))
