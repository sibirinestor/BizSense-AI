"""Fenêtre de service client WhatsApp (24 h par défaut).

Meta autorise une réponse libre dans les 24 h suivant le dernier message du
client. Hors de cette fenêtre, seul un template approuvé peut être envoyé.
Ce module fournit la vérification côté application ; Meta reste l'autorité
finale et peut refuser un envoi malgré un calcul local favorable.

Aucun envoi n'est effectué ici : le service sortant décide d'utiliser un texte
libre, un audio ou un template.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.conversation import Conversation, Message
from app.models.enums import MessageDirection
from app.models.merchant import WhatsAppIdentity


class WhatsAppWindowClosed(RuntimeError):
    """Un envoi libre a été demandé hors de la fenêtre de service client."""

    def __init__(self, message: str = "WhatsApp customer service window is closed.") -> None:
        super().__init__(message)


@dataclass(frozen=True)
class CustomerServiceWindow:
    is_open: bool
    last_inbound_at: datetime | None
    expires_at: datetime | None
    hours: int


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def get_customer_service_window(
    db: Session,
    *,
    wa_id: str,
    phone_number_id: str | None = None,
    now: datetime | None = None,
) -> CustomerServiceWindow:
    settings = get_settings()
    hours = max(1, int(getattr(settings, "whatsapp_customer_service_window_hours", 24)))
    current = _as_utc(now) or datetime.now(timezone.utc)

    identity_stmt = select(WhatsAppIdentity.business_id).where(
        WhatsAppIdentity.wa_id == wa_id
    )
    if phone_number_id:
        identity_stmt = identity_stmt.where(
            WhatsAppIdentity.phone_number_id == phone_number_id
        )
    business_ids = {
        str(row)
        for row in db.execute(identity_stmt).scalars().all()
        if row
    }
    if not business_ids:
        return CustomerServiceWindow(False, None, None, hours)

    conversation_ids = select(Conversation.id).where(
        Conversation.business_id.in_(business_ids),
        Conversation.channel == "whatsapp",
        Conversation.channel_user_id == wa_id,
    )
    last_inbound = db.execute(
        select(func.max(Message.created_at)).where(
            Message.conversation_id.in_(conversation_ids),
            Message.direction == MessageDirection.INBOUND,
        )
    ).scalar()
    last_inbound = _as_utc(last_inbound)
    if last_inbound is None:
        return CustomerServiceWindow(False, None, None, hours)

    expires_at = last_inbound + timedelta(hours=hours)
    return CustomerServiceWindow(
        is_open=current <= expires_at,
        last_inbound_at=last_inbound,
        expires_at=expires_at,
        hours=hours,
    )


def require_freeform_window(
    db: Session,
    *,
    wa_id: str,
    phone_number_id: str | None = None,
    now: datetime | None = None,
) -> CustomerServiceWindow:
    """Lève ``WhatsAppWindowClosed`` si un texte/audio libre est interdit."""
    window = get_customer_service_window(
        db, wa_id=wa_id, phone_number_id=phone_number_id, now=now
    )
    if not window.is_open:
        raise WhatsAppWindowClosed()
    return window
