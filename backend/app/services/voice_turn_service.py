"""Idempotence des tours vocaux.

Un tour vocal peut enregistrer une vente ou une dépense : sa clé d'idempotence
est donc traitée comme une frontière financière, jamais comme un simple cache.

Principes
---------
- **Portée** : ``(provider="voice_turn", idempotency_key="{business_id}:{clé}")``.
  Deux commerces peuvent utiliser la même clé sans se bloquer mutuellement, et
  une clé d'un commerce ne peut jamais atteindre un autre commerce.
- **Conservation** : ``voice_turn_idempotency_retention_hours`` (24 h par défaut).
  Au-delà, l'enregistrement est purgé à la prochaine utilisation de la clé.
- **Requête simultanée** : le premier appelant réserve la clé ; le second reçoit
  ``in_progress`` (409) et ne déclenche aucun traitement.
- **Après timeout** : au-delà de ``voice_turn_idempotency_lock_seconds``, l'issue
  est déclarée inconnue (``outcome_unknown``). Aucun rejeu automatique : un
  nouveau tour exige une nouvelle clé, pour ne jamais risquer une double
  écriture financière.
- **Rejeu** : un tour terminé renvoie exactement la réponse mémorisée, sans
  réexécution.
- **Conflit de clé** : une même clé présentée avec un audio différent renvoie la
  réponse du premier tour. Un nouveau contenu exige une nouvelle clé ; cela
  évite qu'un client puisse réécrire une opération en changeant l'audio.
- **Échec avant traitement** (audio invalide, transcription indisponible) :
  la clé est marquée ``rejected`` et peut être réutilisée en toute sécurité,
  car aucune donnée métier n'a été écrite.

Défense supplémentaire : le tour porte ``external_message_id = clé`` dans la
conversation. Même si l'enregistrement d'idempotence était purgé, la contrainte
d'unicité des messages empêche un second traitement de la même clé.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.conversation import WebhookEvent

VOICE_TURN_PROVIDER = "voice_turn"
VOICE_TURN_EVENT_TYPE = "voice_turn"

STATUS_PROCESSING = "processing"
STATUS_COMPLETED = "completed"
STATUS_REJECTED = "rejected"
STATUS_OUTCOME_UNKNOWN = "outcome_unknown"

# Une clé est fournie par le client : elle ne doit contenir que des caractères
# sûrs et rester courte (la colonne `messages.external_message_id` fait 128).
IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")

OUTCOME_CLAIMED = "claimed"
OUTCOME_REPLAY = "replay"
OUTCOME_IN_PROGRESS = "in_progress"
OUTCOME_UNKNOWN = "outcome_unknown"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_valid_idempotency_key(value: str | None) -> bool:
    return bool(value) and bool(IDEMPOTENCY_KEY_PATTERN.fullmatch(value or ""))


def scoped_key(business_id: str, key: str) -> str:
    return f"{business_id}:{key}"


def _age_seconds(value: datetime | None, now: datetime) -> float:
    if value is None:
        return 0.0
    # SQLite peut rendre un datetime naïf malgré timezone=True : il est stocké
    # en UTC par `utcnow`, on le relit donc comme tel.
    reference = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return (now - reference).total_seconds()


@dataclass
class ClaimResult:
    outcome: str
    record: WebhookEvent | None = None
    stored_status_code: int | None = None
    stored_body: dict[str, Any] | None = None


def _stored_payload(record: WebhookEvent) -> tuple[int | None, dict[str, Any] | None]:
    if not record.payload:
        return None, None
    try:
        data = json.loads(record.payload)
    except ValueError:
        return None, None
    if not isinstance(data, dict):
        return None, None
    status_code = data.get("status_code")
    body = data.get("body")
    return (
        status_code if isinstance(status_code, int) else None,
        body if isinstance(body, dict) else None,
    )


def _find(db: Session, full_key: str) -> WebhookEvent | None:
    return db.execute(
        select(WebhookEvent).where(
            WebhookEvent.provider == VOICE_TURN_PROVIDER,
            WebhookEvent.idempotency_key == full_key,
        )
    ).scalar_one_or_none()


def _classify(record: WebhookEvent, *, now: datetime, lock_seconds: float) -> ClaimResult:
    if record.status == STATUS_COMPLETED:
        status_code, body = _stored_payload(record)
        if status_code is None or body is None:
            # Réponse illisible (enregistrement altéré) : ne pas inventer un
            # succès ni rejouer le tour.
            return ClaimResult(OUTCOME_UNKNOWN, record)
        return ClaimResult(
            OUTCOME_REPLAY, record, stored_status_code=status_code, stored_body=body
        )
    if record.status == STATUS_PROCESSING:
        if _age_seconds(record.received_at, now) <= lock_seconds:
            return ClaimResult(OUTCOME_IN_PROGRESS, record)
        # Un tour bloqué n'est jamais rejoué à l'aveugle : il a peut-être déjà
        # écrit une opération avant de perdre sa réponse.
        return ClaimResult(OUTCOME_UNKNOWN, record)
    # `outcome_unknown`, ou tout statut inattendu : ne rien réexécuter.
    return ClaimResult(OUTCOME_UNKNOWN, record)


def claim_turn(
    db: Session,
    *,
    business_id: str,
    key: str,
    now: datetime | None = None,
) -> ClaimResult:
    """Réserve la clé du tour, ou renvoie l'état déjà connu."""
    settings = get_settings()
    now_dt = now or utcnow()
    retention = timedelta(hours=max(1, settings.voice_turn_idempotency_retention_hours))
    lock_seconds = float(max(1, settings.voice_turn_idempotency_lock_seconds))
    full_key = scoped_key(business_id, key)

    # Purge limitée à ce commerce : la conservation annoncée est réelle, sans
    # balayage global de la table à chaque tour.
    db.execute(
        delete(WebhookEvent).where(
            WebhookEvent.provider == VOICE_TURN_PROVIDER,
            WebhookEvent.idempotency_key.startswith(f"{business_id}:", autoescape=True),
            WebhookEvent.received_at < now_dt - retention,
        )
    )
    db.commit()

    record = _find(db, full_key)
    if record is not None:
        if record.status == STATUS_REJECTED:
            # Aucune écriture métier n'a eu lieu : la même clé peut repartir.
            claimed = db.execute(
                update(WebhookEvent)
                .where(
                    WebhookEvent.id == record.id,
                    WebhookEvent.status == STATUS_REJECTED,
                )
                .values(
                    status=STATUS_PROCESSING,
                    received_at=now_dt,
                    processed_at=None,
                    payload=None,
                    error_message=None,
                )
            )
            db.commit()
            if claimed.rowcount == 1:
                db.refresh(record)
                return ClaimResult(OUTCOME_CLAIMED, record)
            record = _find(db, full_key)
            if record is None:
                return ClaimResult(OUTCOME_IN_PROGRESS, None)
        return _classify(record, now=now_dt, lock_seconds=lock_seconds)

    record = WebhookEvent(
        provider=VOICE_TURN_PROVIDER,
        idempotency_key=full_key,
        event_type=VOICE_TURN_EVENT_TYPE,
        status=STATUS_PROCESSING,
        received_at=now_dt,
    )
    db.add(record)
    try:
        db.commit()
    except IntegrityError:
        # Course entre deux requêtes : la contrainte d'unicité désigne un
        # gagnant, le perdant lit l'état au lieu d'exécuter.
        db.rollback()
        existing = _find(db, full_key)
        if existing is None:
            return ClaimResult(OUTCOME_IN_PROGRESS, None)
        return _classify(existing, now=now_dt, lock_seconds=lock_seconds)
    db.refresh(record)
    return ClaimResult(OUTCOME_CLAIMED, record)


def complete_turn(
    db: Session,
    record: WebhookEvent,
    *,
    status_code: int,
    body: dict[str, Any],
    now: datetime | None = None,
) -> None:
    """Mémorise la réponse finale, rejouable telle quelle."""
    record.status = STATUS_COMPLETED
    record.payload = json.dumps(
        {"status_code": status_code, "body": body}, ensure_ascii=False
    )
    record.processed_at = now or utcnow()
    record.error_message = None
    db.commit()


def reject_turn(
    db: Session,
    record: WebhookEvent,
    *,
    reason: str,
    now: datetime | None = None,
) -> None:
    """Échec avant toute écriture métier : la clé redevient réutilisable."""
    record.status = STATUS_REJECTED
    record.payload = None
    record.error_message = reason[:500]
    record.processed_at = now or utcnow()
    db.commit()


def mark_outcome_unknown(
    db: Session,
    record: WebhookEvent,
    *,
    reason: str,
    now: datetime | None = None,
) -> None:
    """Le tour a peut-être écrit : aucun rejeu avec cette clé."""
    record.status = STATUS_OUTCOME_UNKNOWN
    record.payload = None
    record.error_message = reason[:500]
    record.processed_at = now or utcnow()
    db.commit()
