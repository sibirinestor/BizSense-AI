from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Awaitable

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.intelligence import (
    BusinessNotification,
    BusinessNotificationPreference,
    NotificationDelivery,
)
from app.models.merchant import WhatsAppIdentity
from app.services.financial_calendar import business_now

# Statuts de livraison possibles.
DELIVERY_PENDING = "pending"
DELIVERY_PROCESSING = "processing"
DELIVERY_DELIVERED = "delivered"
DELIVERY_FAILED = "failed"
DELIVERY_SKIPPED = "skipped"
DELIVERY_DEFERRED = "deferred"

# Canaux externes gérés par l'outbox.
EXTERNAL_CHANNELS = {"whatsapp", "push"}
# Canaux synchrones (pas de retry externe).
SYNC_CHANNELS = {"in_app", "voice"}

# Backoff pour les erreurs temporaires (secondes).
_RETRY_BASE_SECONDS = 30
_RETRY_MAX_SECONDS = 3600
_MAX_ATTEMPTS_DEFAULT = 5


def _preferences_or_create(db: Session, business_id: str) -> BusinessNotificationPreference:
    from app.services.notification_service import _preferences_or_create as _get_prefs

    return _get_prefs(db, business_id)


def resolve_whatsapp_recipient(db: Session, business_id: str) -> str | None:
    """Retourne le wa_id lié au commerçant, ou None."""
    identity = db.execute(
        select(WhatsAppIdentity).where(
            WhatsAppIdentity.business_id == business_id,
            WhatsAppIdentity.is_primary.is_(True),
        )
    ).scalars().first()
    if identity is None:
        identity = db.execute(
            select(WhatsAppIdentity).where(WhatsAppIdentity.business_id == business_id)
        ).scalars().first()
    if identity is None:
        return None
    return identity.wa_id_e164 or identity.wa_id


def has_whatsapp_consent(db: Session, business_id: str) -> bool:
    prefs = _preferences_or_create(db, business_id)
    return bool(getattr(prefs, "whatsapp_consent", False))


def _is_quiet_for_channel(
    prefs: BusinessNotificationPreference, channel: str, now: datetime
) -> bool:
    from app.services.notification_service import _is_quiet

    if channel == "in_app":
        return False
    return _is_quiet(prefs, now)


def _next_allowed_time_for_channel(
    prefs: BusinessNotificationPreference, now: datetime
) -> datetime:
    from app.services.notification_service import _next_allowed_time

    return _next_allowed_time(prefs, now)


def enqueue_deliveries(
    db: Session,
    notification: BusinessNotification,
    channels: list[str],
    now: datetime | None = None,
) -> list[NotificationDelivery]:
    """Crée une livraison indépendante par canal.

    Les canaux synchrones sont marqués delivered/skipped immédiatement.
    Les canaux externes sont mis en pending pour traitement par le worker.
    """
    if now is None:
        now = business_now(None)

    prefs = _preferences_or_create(db, notification.business_id)
    enabled_channels = channels
    deliveries: list[NotificationDelivery] = []

    for channel in enabled_channels:
        # Idempotence : ne pas créer de doublon.
        existing = db.execute(
            select(NotificationDelivery).where(
                NotificationDelivery.notification_id == notification.id,
                NotificationDelivery.channel == channel,
            )
        ).scalars().first()
        if existing is not None:
            deliveries.append(existing)
            continue


        if channel == "in_app":
            status = DELIVERY_DELIVERED
            error_code = None
            next_attempt = None
        elif channel == "voice":
            quiet = _is_quiet_for_channel(prefs, channel, now)
            if quiet:
                status = DELIVERY_SKIPPED
                error_code = "quiet_hours"
            else:
                status = DELIVERY_DELIVERED
                error_code = None
            next_attempt = None
        elif channel in EXTERNAL_CHANNELS:
            # Vérifier les conditions avant de mettre en pending.
            if channel == "whatsapp":
                if not has_whatsapp_consent(db, notification.business_id):
                    status = DELIVERY_SKIPPED
                    error_code = "no_consent"
                    next_attempt = None
                elif resolve_whatsapp_recipient(db, notification.business_id) is None:
                    status = DELIVERY_SKIPPED
                    error_code = "no_recipient"
                    next_attempt = None
                else:
                    status = DELIVERY_PENDING
                    error_code = None
                    next_attempt = now
            else:
                # push : non configuré pour l'instant
                status = DELIVERY_SKIPPED
                error_code = "not_configured"
                next_attempt = None
        else:
            status = DELIVERY_SKIPPED
            error_code = "unknown_channel"
            next_attempt = None

        delivery = NotificationDelivery(
            business_id=notification.business_id,
            notification_id=notification.id,
            channel=channel,
            status=status,
            error_code=error_code,
            attempt_count=0,
            max_attempts=_MAX_ATTEMPTS_DEFAULT,
            next_attempt_at=next_attempt,
            attempted_at=now,
        )
        try:
            with db.begin_nested():
                db.add(delivery)
                db.flush()
        except IntegrityError:
            existing = db.execute(
                select(NotificationDelivery).where(
                    NotificationDelivery.notification_id == notification.id,
                    NotificationDelivery.channel == channel,
                )
            ).scalars().first()
            if existing is not None:
                deliveries.append(existing)
                continue
            raise
        deliveries.append(delivery)

    return deliveries


def _backoff_seconds(attempt: int) -> float:
    base = _RETRY_BASE_SECONDS * (2 ** max(0, attempt - 1))
    jitter = random.uniform(0, base * 0.25)
    return min(base + jitter, _RETRY_MAX_SECONDS)


def process_delivery(
    db: Session,
    delivery: NotificationDelivery,
    notification: BusinessNotification,
    sender: Callable[[BusinessNotification, str], Any],
    now: datetime | None = None,
) -> NotificationDelivery:
    """Traite une livraison externe unique.

    Le sender est injectable pour les tests. Il doit retourner un dict avec
    au moins ``external_message_id`` en cas de succès, ou lever une exception.
    La revendication est atomique pour éviter le double traitement concurrent.
    """
    if now is None:
        now = business_now(None)

    # Recharger l'état courant pour éviter les décisions sur données périmées.
    try:
        db.refresh(delivery)
    except Exception:  # noqa: BLE001
        pass

    # Sécurité : la notification doit appartenir au même commerce.
    if notification.business_id != delivery.business_id:
        delivery.status = DELIVERY_FAILED
        delivery.error_code = "business_mismatch"
        delivery.completed_at = now
        db.add(delivery)
        db.commit()
        return delivery

    if delivery.status not in (DELIVERY_PENDING, DELIVERY_FAILED, DELIVERY_DEFERRED):
        return delivery

    if delivery.next_attempt_at is not None:
        next_attempt = delivery.next_attempt_at
        if next_attempt.tzinfo is None:
            next_attempt = next_attempt.replace(tzinfo=timezone.utc)
        if next_attempt > now:
            return delivery

    if delivery.attempt_count >= delivery.max_attempts:
        delivery.status = DELIVERY_FAILED
        delivery.error_code = "max_attempts_exceeded"
        delivery.completed_at = now
        db.add(delivery)
        db.commit()
        return delivery

    # Vérifications préalables sans consommer de tentative.
    if delivery.channel == "whatsapp" and not has_whatsapp_consent(db, delivery.business_id):
        delivery.status = DELIVERY_SKIPPED
        delivery.error_code = "no_consent"
        delivery.completed_at = now
        db.add(delivery)
        db.commit()
        return delivery

    prefs = _preferences_or_create(db, delivery.business_id)
    if delivery.channel != "in_app" and _is_quiet_for_channel(prefs, delivery.channel, now):
        delivery.status = DELIVERY_DEFERRED
        delivery.error_code = "quiet_hours"
        delivery.next_attempt_at = _next_allowed_time_for_channel(prefs, now)
        delivery.completed_at = None
        db.add(delivery)
        db.commit()
        db.refresh(delivery)
        return delivery

    recipient_check = resolve_whatsapp_recipient(db, delivery.business_id) if delivery.channel == "whatsapp" else None
    if delivery.channel == "whatsapp" and recipient_check is None:
        delivery.status = DELIVERY_SKIPPED
        delivery.error_code = "no_recipient"
        delivery.completed_at = now
        db.add(delivery)
        db.commit()
        return delivery

    # Revendication atomique.
    claim_stmt = (
        update(NotificationDelivery)
        .where(
            NotificationDelivery.id == delivery.id,
            NotificationDelivery.status.in_([DELIVERY_PENDING, DELIVERY_FAILED, DELIVERY_DEFERRED]),
        )
        .values(
            status=DELIVERY_PROCESSING,
            started_at=now,
            attempt_count=NotificationDelivery.attempt_count + 1,
        )
    )
    result = db.execute(claim_stmt)
    if getattr(result, "rowcount", 0) == 0:
        db.rollback()
        db.refresh(delivery)
        return delivery
    db.commit()
    db.refresh(delivery)

    recipient = resolve_whatsapp_recipient(db, delivery.business_id)
    if recipient is None:
        delivery.status = DELIVERY_SKIPPED
        delivery.error_code = "no_recipient"
        delivery.completed_at = now
        db.add(delivery)
        db.commit()
        return delivery

    try:
        raw_result = sender(notification, recipient)
        # Support sync or async sender sans bloquer la boucle.
        import asyncio
        import concurrent.futures

        if asyncio.iscoroutine(raw_result):
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(asyncio.run, raw_result)
                raw_result = future.result()
        external_id = None
        if isinstance(raw_result, dict):
            external_id = raw_result.get("external_message_id") or raw_result.get("message_id")
        delivery.status = DELIVERY_DELIVERED
        delivery.external_message_id = external_id
        delivery.provider = "whatsapp_cloud"
        delivery.completed_at = now
        delivery.error_code = None
        delivery.error_detail = None
        delivery.next_attempt_at = None
    except Exception as exc:  # noqa: BLE001
        delivery.status = DELIVERY_FAILED
        error_code = getattr(exc, "error_code", None) or "delivery_failed"
        delivery.error_code = error_code
        delivery.error_detail = str(exc)[:500]
        permanent = bool(getattr(exc, "permanent", False))
        if permanent:
            delivery.next_attempt_at = None
            delivery.completed_at = now
        else:
            delivery.next_attempt_at = now + timedelta(seconds=_backoff_seconds(delivery.attempt_count))
            delivery.completed_at = None

    db.add(delivery)
    db.commit()
    db.refresh(delivery)
    return delivery


def process_pending_deliveries(
    db: Session,
    limit: int = 50,
    sender: Callable[[BusinessNotification, str], Awaitable[dict[str, Any]]] | None = None,
    now: datetime | None = None,
) -> list[NotificationDelivery]:
    """Traite les livraisons en attente (outbox)."""
    if now is None:
        now = business_now(None)

    if sender is None:
        # Par défaut, aucun envoi réel : les livraisons restent en pending.
        return []

    stmt = (
        select(NotificationDelivery)
        .where(
            NotificationDelivery.status.in_([DELIVERY_PENDING, DELIVERY_FAILED, DELIVERY_DEFERRED]),
            NotificationDelivery.next_attempt_at.is_not(None),
        )
        .order_by(NotificationDelivery.next_attempt_at.asc())
        .limit(limit)
    )
    all_candidates = list(db.execute(stmt).scalars().all())
    deliveries = []
    for d in all_candidates:
        na = d.next_attempt_at
        if na.tzinfo is None:
            na = na.replace(tzinfo=timezone.utc)
        if na <= now:
            deliveries.append(d)
    deliveries = deliveries[:limit]
    results: list[NotificationDelivery] = []
    for delivery in deliveries:
        notification = db.execute(
            select(BusinessNotification).where(
                BusinessNotification.id == delivery.notification_id
            )
        ).scalars().first()
        if notification is None:
            delivery.status = DELIVERY_FAILED
            delivery.error_code = "notification_not_found"
            delivery.completed_at = now
            db.add(delivery)
            db.commit()
            results.append(delivery)
            continue
        processed = process_delivery(db, delivery, notification, sender, now=now)
        results.append(processed)
    return results


def recover_stuck_deliveries(
    db: Session,
    stuck_timeout_seconds: int = 300,
    now: datetime | None = None,
) -> list[NotificationDelivery]:
    """Remet en pending les livraisons bloquées en processing."""
    if now is None:
        now = business_now(None)
    cutoff = now - timedelta(seconds=stuck_timeout_seconds)
    stmt = select(NotificationDelivery).where(
        NotificationDelivery.status == DELIVERY_PROCESSING,
        NotificationDelivery.started_at.is_not(None),
    )
    all_processing = list(db.execute(stmt).scalars().all())
    stuck = []
    for d in all_processing:
        sa = d.started_at
        if sa.tzinfo is None:
            sa = sa.replace(tzinfo=timezone.utc)
        if sa <= cutoff:
            stuck.append(d)
    recovered: list[NotificationDelivery] = []
    for delivery in stuck:
        if delivery.attempt_count >= delivery.max_attempts:
            delivery.status = DELIVERY_FAILED
            delivery.error_code = "max_attempts_exceeded"
            delivery.completed_at = now
        else:
            delivery.status = DELIVERY_PENDING
            delivery.next_attempt_at = now
            delivery.started_at = None
        db.add(delivery)
        recovered.append(delivery)
    db.commit()
    return recovered


def retry_delivery(
    db: Session, delivery_id: str, now: datetime | None = None
) -> NotificationDelivery | None:
    """Remet une livraison échouée en pending pour une nouvelle tentative."""
    if now is None:
        now = business_now(None)
    delivery = db.execute(
        select(NotificationDelivery).where(NotificationDelivery.id == delivery_id)
    ).scalars().first()
    if delivery is None:
        return None
    if delivery.status not in (DELIVERY_FAILED, DELIVERY_DEFERRED):
        return delivery
    if delivery.attempt_count >= delivery.max_attempts:
        # Ne pas réarmer une livraison qui a épuisé ses tentatives.
        return delivery
    delivery.status = DELIVERY_PENDING
    delivery.next_attempt_at = now
    delivery.error_code = None
    delivery.error_detail = None
    db.add(delivery)
    db.commit()
    db.refresh(delivery)
    return delivery
