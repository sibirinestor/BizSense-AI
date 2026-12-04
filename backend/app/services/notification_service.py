from __future__ import annotations

import json
from datetime import datetime, time, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.intelligence import (
    BusinessNotification,
    BusinessNotificationPreference,
    NotificationDelivery,
)
from app.schemas.intelligence import (
    NotificationList,
    NotificationPreferenceRead,
    NotificationPreferenceUpdate,
    NotificationRead,
)
from app.services.financial_calendar import business_now


DEFAULT_CATEGORIES = ["sales", "expenses", "stock", "receivables", "cash", "report"]
DEFAULT_CHANNELS = ["in_app", "voice"]
VALID_STATUSES = {"unread", "read", "dismissed"}


def _parse_json_list(value: str | None, default: list[str]) -> list[str]:
    if not value:
        return list(default)
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return list(default)
    if not isinstance(data, list):
        return list(default)
    return [str(item) for item in data]


def _preferences_or_create(db: Session, business_id: str) -> BusinessNotificationPreference:
    prefs = db.execute(
        select(BusinessNotificationPreference).where(
            BusinessNotificationPreference.business_id == business_id
        )
    ).scalars().first()
    if prefs is None:
        prefs = BusinessNotificationPreference(
            business_id=business_id,
            enabled_categories_json=json.dumps(DEFAULT_CATEGORIES),
            channels_json=json.dumps(DEFAULT_CHANNELS),
        )
        db.add(prefs)
        db.commit()
        db.refresh(prefs)
    return prefs


def _to_read(prefs: BusinessNotificationPreference) -> NotificationPreferenceRead:
    return NotificationPreferenceRead(
        business_id=prefs.business_id,
        enabled_categories=_parse_json_list(prefs.enabled_categories_json, DEFAULT_CATEGORIES),  # type: ignore[arg-type]
        channels=_parse_json_list(prefs.channels_json, DEFAULT_CHANNELS),  # type: ignore[arg-type]
        quiet_hours_start=prefs.quiet_hours_start,
        quiet_hours_end=prefs.quiet_hours_end,
        daily_report_enabled=prefs.daily_report_enabled,
        daily_report_time=prefs.daily_report_time,
        weekly_report_enabled=prefs.weekly_report_enabled,
        weekly_report_time=prefs.weekly_report_time,
        monthly_report_enabled=prefs.monthly_report_enabled,
        monthly_report_time=prefs.monthly_report_time,
        paused_until=prefs.paused_until,
    )


def get_preferences(db: Session, business_id: str) -> NotificationPreferenceRead:
    return _to_read(_preferences_or_create(db, business_id))


def update_preferences(
    db: Session, business_id: str, payload: NotificationPreferenceUpdate
) -> NotificationPreferenceRead:
    prefs = _preferences_or_create(db, business_id)
    if payload.enabled_categories is not None:
        prefs.enabled_categories_json = json.dumps(payload.enabled_categories)
    if payload.channels is not None:
        prefs.channels_json = json.dumps(payload.channels)
    if "quiet_hours_start" in payload.model_fields_set:
        prefs.quiet_hours_start = payload.quiet_hours_start
    if "quiet_hours_end" in payload.model_fields_set:
        prefs.quiet_hours_end = payload.quiet_hours_end
    if payload.daily_report_enabled is not None:
        prefs.daily_report_enabled = payload.daily_report_enabled
    if payload.daily_report_time is not None:
        prefs.daily_report_time = payload.daily_report_time
    if payload.weekly_report_enabled is not None:
        prefs.weekly_report_enabled = payload.weekly_report_enabled
    if payload.weekly_report_time is not None:
        prefs.weekly_report_time = payload.weekly_report_time
    if payload.monthly_report_enabled is not None:
        prefs.monthly_report_enabled = payload.monthly_report_enabled
    if payload.monthly_report_time is not None:
        prefs.monthly_report_time = payload.monthly_report_time
    if "paused_until" in payload.model_fields_set:
        prefs.paused_until = payload.paused_until
    db.add(prefs)
    db.commit()
    db.refresh(prefs)
    return _to_read(prefs)


def _parse_time(value: str | None) -> time | None:
    if not value:
        return None
    try:
        hour, minute = value.split(":")
        return time(int(hour), int(minute))
    except (ValueError, AttributeError):
        return None


def _is_quiet(prefs: BusinessNotificationPreference, now: datetime) -> bool:
    if prefs.paused_until is not None and now < prefs.paused_until:
        return True
    start = _parse_time(prefs.quiet_hours_start)
    end = _parse_time(prefs.quiet_hours_end)
    if start is None or end is None:
        return False
    current = now.timetz().replace(tzinfo=None) if now.tzinfo else now.time()
    if start <= end:
        return start <= current <= end
    return current >= start or current <= end


def _next_allowed_time(prefs: BusinessNotificationPreference, now: datetime) -> datetime:
    # Simple: next day 06:00 if quiet; good enough for MVP.
    if not _is_quiet(prefs, now):
        return now
    tomorrow = now.date() + (timedelta(days=1) if now.time().hour >= 6 else timedelta(days=0))
    return datetime.combine(tomorrow, time(6, 0), tzinfo=now.tzinfo or timezone.utc)


def _notification_to_read(item: BusinessNotification) -> NotificationRead:
    try:
        data = json.loads(item.data_json or "{}")
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return NotificationRead(
        id=item.id,
        business_id=item.business_id,
        category=item.category,
        priority=item.priority,
        title=item.title,
        body=item.body,
        data=data,
        status=item.status,
        scheduled_for=item.scheduled_for,
        created_at=item.created_at,
        read_at=item.read_at,
    )


def create_notification(
    db: Session,
    business_id: str,
    *,
    category: str,
    priority: str = "normal",
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
    dedup_key: str,
    channels: list[str] | None = None,
    now: datetime | None = None,
) -> BusinessNotification | None:
    if now is None:
        now = business_now(None)
    prefs = _preferences_or_create(db, business_id)
    enabled = _parse_json_list(prefs.enabled_categories_json, DEFAULT_CATEGORIES)
    if category not in enabled:
        return None
    if prefs.paused_until is not None and now < prefs.paused_until:
        return None
    if channels is None:
        channels = _parse_json_list(prefs.channels_json, DEFAULT_CHANNELS)
    if not channels:
        return None

    quiet = _is_quiet(prefs, now)
    scheduled_for = _next_allowed_time(prefs, now) if quiet else now

    # Existing dedup.
    existing = db.execute(
        select(BusinessNotification).where(
            BusinessNotification.business_id == business_id,
            BusinessNotification.dedup_key == dedup_key,
        )
    ).scalars().first()
    if existing is not None:
        return existing

    notification = BusinessNotification(
        business_id=business_id,
        category=category,
        priority=priority,
        title=title,
        body=body,
        data_json=json.dumps(data or {}, default=str, ensure_ascii=False),
        dedup_key=dedup_key,
        status="unread",
        scheduled_for=scheduled_for,
    )
    db.add(notification)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.execute(
            select(BusinessNotification).where(
                BusinessNotification.business_id == business_id,
                BusinessNotification.dedup_key == dedup_key,
            )
        ).scalars().first()
        return existing

    for channel in channels:
        if channel in ("push", "whatsapp"):
            status = "skipped"
            error = "not_configured"
        elif quiet:
            status = "skipped"
            error = "quiet_hours"
        else:
            status = "delivered"
            error = None
        db.add(
            NotificationDelivery(
                business_id=business_id,
                notification_id=notification.id,
                channel=channel,
                status=status,
                error_code=error,
                attempted_at=now,
            )
        )
    db.commit()
    db.refresh(notification)
    return notification


def list_notifications(
    db: Session,
    business_id: str,
    *,
    unread_only: bool = False,
    limit: int = 50,
    now: datetime | None = None,
) -> NotificationList:
    if now is None:
        now = business_now(None)
    stmt = select(BusinessNotification).where(
        BusinessNotification.business_id == business_id,
        BusinessNotification.scheduled_for <= now,
    )
    if unread_only:
        stmt = stmt.where(BusinessNotification.status == "unread")
    stmt = stmt.order_by(BusinessNotification.created_at.desc()).limit(limit)
    items = list(db.execute(stmt).scalars().all())
    unread_count = int(
        db.execute(
            select(__import__("sqlalchemy").func.count(BusinessNotification.id)).where(
                BusinessNotification.business_id == business_id,
                BusinessNotification.status == "unread",
                BusinessNotification.scheduled_for <= now,
            )
        ).scalar()
        or 0
    )
    return NotificationList(
        unread_count=unread_count,
        items=[_notification_to_read(item) for item in items],
    )


def mark_read(db: Session, business_id: str, notification_id: str, now: datetime | None = None) -> NotificationRead | None:
    if now is None:
        now = business_now(None)
    item = db.execute(
        select(BusinessNotification).where(
            BusinessNotification.id == notification_id,
            BusinessNotification.business_id == business_id,
        )
    ).scalars().first()
    if item is None:
        return None
    item.status = "read"
    item.read_at = now
    db.add(item)
    db.commit()
    db.refresh(item)
    return _notification_to_read(item)


def mark_all_read(db: Session, business_id: str, now: datetime | None = None) -> int:
    if now is None:
        now = business_now(None)
    items = list(
        db.execute(
            select(BusinessNotification).where(
                BusinessNotification.business_id == business_id,
                BusinessNotification.status == "unread",
            )
        ).scalars().all()
    )
    for item in items:
        item.status = "read"
        item.read_at = now
        db.add(item)
    db.commit()
    return len(items)


def dismiss(db: Session, business_id: str, notification_id: str) -> bool:
    item = db.execute(
        select(BusinessNotification).where(
            BusinessNotification.id == notification_id,
            BusinessNotification.business_id == business_id,
        )
    ).scalars().first()
    if item is None:
        return False
    item.status = "dismissed"
    db.add(item)
    db.commit()
    return True
