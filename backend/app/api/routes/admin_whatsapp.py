from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.config import get_settings
from app.core.rbac import Permission
from app.models.conversation import Conversation, Message, WebhookEvent
from app.services.admin_pii import (
    InvalidReason,
    clean_reason,
    mask_phone,
    redact_sensitive_text,
)
from app.services.admin_query_service import paginate, pagination_meta
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin/whatsapp", tags=["admin-whatsapp"])


def _iso(value):
    return value.isoformat() if value is not None else None


def _mask(value: str | None, visible: int = 4) -> str | None:
    if not value:
        return None
    if len(value) <= visible:
        return "•" * len(value)
    return f"{'•' * (len(value) - visible)}{value[-visible:]}"


def _conversation_dict(conversation: Conversation) -> dict[str, Any]:
    return {
        "id": conversation.id,
        "business_id": conversation.business_id,
        "channel": conversation.channel,
        "participant": mask_phone(conversation.channel_user_id),
        "state": conversation.state.value if hasattr(conversation.state, "value") else str(conversation.state),
        "last_message_at": _iso(conversation.last_message_at),
        "created_at": _iso(conversation.created_at),
    }


@router.get("/status")
def whatsapp_supervision_status(
    _admin=Depends(require_admin_permission(Permission.ADMIN_WHATSAPP_READ)),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    provider = (settings.whatsapp_provider or "simulated").strip().lower()
    configured = bool(
        provider in {"cloud", "meta"}
        and settings.whatsapp_access_token
        and settings.whatsapp_phone_number_id
        and settings.whatsapp_app_secret
    )
    cutoff = datetime.now(timezone.utc) - timedelta(days=1)

    last_webhook = db.execute(
        select(WebhookEvent).order_by(WebhookEvent.received_at.desc()).limit(1)
    ).scalar_one_or_none()
    last_inbound = db.execute(
        select(Message)
        .where(Message.direction == "inbound")
        .order_by(Message.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    last_outbound = db.execute(
        select(Message)
        .where(
            Message.direction == "outbound",
            Message.status.in_(["sent", "delivered", "read"]),
        )
        .order_by(Message.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    conversations = int(db.execute(select(func.count(Conversation.id))).scalar_one() or 0)
    messages = int(db.execute(select(func.count(Message.id))).scalar_one() or 0)
    processed = int(
        db.execute(
            select(func.count(Message.id)).where(Message.status == "processed")
        ).scalar_one()
        or 0
    )
    failed = int(
        db.execute(
            select(func.count(Message.id)).where(Message.status == "failed")
        ).scalar_one()
        or 0
    )
    recent_webhook_errors = int(
        db.execute(
            select(func.count(WebhookEvent.id)).where(
                WebhookEvent.status.in_(["failed", "error"]),
                WebhookEvent.received_at >= cutoff,
            )
        ).scalar_one()
        or 0
    )

    return {
        "provider": provider,
        "cloud_configured": configured,
        "display_phone_number": mask_phone(
            getattr(settings, "whatsapp_business_phone_number", "") or settings.whatsapp_display_phone_number
        ),
        "phone_number_id_masked": _mask(settings.whatsapp_phone_number_id),
        "webhook": {
            "last_received_at": _iso(last_webhook.received_at) if last_webhook else None,
            "last_status": last_webhook.status if last_webhook else None,
            "recent_errors": recent_webhook_errors,
        },
        "last_inbound_at": _iso(last_inbound.created_at) if last_inbound else None,
        "last_outbound_success_at": _iso(last_outbound.created_at) if last_outbound else None,
        "counts": {
            "conversations": conversations,
            "messages": messages,
            "processed_messages": processed,
            "failed_messages": failed,
        },
        "note": "Aucun token, secret ou identifiant complet n'est exposé par cette route.",
    }


@router.get("/conversations")
def list_conversations(
    page: int = 1,
    page_size: int = 25,
    _admin=Depends(require_admin_permission(Permission.ADMIN_WHATSAPP_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(Conversation).order_by(Conversation.last_message_at.desc())
    rows, total = paginate(db, stmt, page, page_size)
    return {
        "items": [_conversation_dict(row) for row in rows],
        "pagination": pagination_meta(page, page_size, total),
    }


@router.get("/conversations/{conversation_id}")
def read_conversation(
    conversation_id: str,
    reason: str | None = Query(default=None, max_length=500, description="Motif de la consultation"),
    admin=Depends(require_admin_permission(Permission.ADMIN_CONVERSATION_READ)),
    db: Session = Depends(get_db),
):
    try:
        cleaned_reason = clean_reason(reason)
    except InvalidReason as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    messages = db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
    ).scalars().all()
    record_audit(
        db,
        action="admin.conversation.read",
        resource_type="conversation",
        resource_id=conversation_id,
        business_id=conversation.business_id,
        actor=admin,
        metadata={"reason": cleaned_reason, "message_count": len(messages)},
    )
    db.commit()
    return {
        "conversation": _conversation_dict(conversation),
        "messages": [
            {
                "id": message.id,
                "direction": message.direction.value
                if hasattr(message.direction, "value")
                else str(message.direction),
                "type": message.message_type.value
                if hasattr(message.message_type, "value")
                else str(message.message_type),
                "status": message.status.value
                if hasattr(message.status, "value")
                else str(message.status),
                "body_text": redact_sensitive_text(message.body_text),
                "created_at": _iso(message.created_at),
            }
            for message in messages
        ],
        "audit_note": "Cette consultation a été journalisée avec le motif fourni.",
    }
