"""Application des statuts de livraison WhatsApp aux messages sortants.

Le webhook Meta ne doit jamais mettre à jour un message d'un autre commerce.
Le filtrage par ``phone_number_id`` relie le statut au tenant réel avant toute
écriture. Les statuts Meta pouvant arriver dans le désordre, seuls les progrès
``sent -> delivered -> read`` sont appliqués ; un échec reste terminal.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.whatsapp_events import NormalizedWhatsAppStatus
from app.models.conversation import Message
from app.models.enums import MessageDirection, MessageStatus
from app.models.merchant import WhatsAppIdentity

logger = logging.getLogger(__name__)

# ``failed`` est traité à part : c'est un état terminal, pas un rang de progrès.
_STATUS_RANK: dict[MessageStatus, int] = {
    MessageStatus.SENT: 0,
    MessageStatus.DELIVERED: 1,
    MessageStatus.READ: 2,
}


@dataclass(frozen=True)
class StatusUpdateResult:
    applied: bool
    reason: str
    previous_status: MessageStatus | None = None
    new_status: MessageStatus | None = None


def _business_ids_for_number(db: Session, phone_number_id: str) -> set[str]:
    rows = db.execute(
        select(WhatsAppIdentity.business_id).where(
            WhatsAppIdentity.phone_number_id == phone_number_id
        )
    ).scalars().all()
    return {str(row) for row in rows if row}


def _find_outbound_message(
    db: Session, external_message_id: str, phone_number_id: str | None
) -> Message | None:
    stmt = select(Message).where(
        Message.external_message_id == external_message_id,
        Message.direction == MessageDirection.OUTBOUND,
    )
    if phone_number_id:
        business_ids = _business_ids_for_number(db, phone_number_id)
        if not business_ids:
            # Aucune identité connue pour ce numéro : impossible de prouver le
            # tenant. Ne jamais écrire sur un message trouvé par le seul ID.
            return None
        stmt = stmt.where(Message.business_id.in_(business_ids))
    return db.execute(stmt.order_by(Message.created_at.desc())).scalars().first()


def apply_status_event(
    db: Session,
    status: NormalizedWhatsAppStatus,
    *,
    phone_number_id: str | None = None,
) -> StatusUpdateResult:
    """Applique un statut normalisé. L'appelant reste responsable du commit."""
    try:
        new_status = MessageStatus(status.status)
    except ValueError:
        return StatusUpdateResult(False, "unsupported_status")
    if new_status is not MessageStatus.FAILED and new_status not in _STATUS_RANK:
        return StatusUpdateResult(False, "unsupported_status")

    message = _find_outbound_message(
        db,
        status.external_message_id,
        phone_number_id or status.channel.phone_number_id or None,
    )
    if message is None:
        return StatusUpdateResult(False, "message_not_found")

    previous = message.status
    if new_status is MessageStatus.FAILED:
        code = status.error_code
        logger.error("WhatsApp delivery failed (Meta code %s)", code)
        message.status = MessageStatus.FAILED
        message.error_message = f"Meta code {code}" if code is not None else "Meta delivery failed"
        return StatusUpdateResult(True, "failed", previous, MessageStatus.FAILED)

    if previous in _STATUS_RANK and _STATUS_RANK[new_status] > _STATUS_RANK[previous]:
        # Meta ne garantit pas l'ordre des statuts : ne jamais revenir en arrière.
        message.status = new_status
        return StatusUpdateResult(True, "advanced", previous, new_status)
    return StatusUpdateResult(False, "not_advanced", previous, previous)
