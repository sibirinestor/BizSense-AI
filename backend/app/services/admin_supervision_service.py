from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, Message, WebhookEvent
from app.models.enums import UserRole
from app.models.finance import Transaction
from app.models.accounting import DailyAccountClose
from app.models.merchant import Business, User


def _last_days(count: int = 7) -> list[date]:
    today = datetime.now(timezone.utc).date()
    return [today - timedelta(days=offset) for offset in reversed(range(count))]


def _merchant_count(db: Session, *conditions) -> int:
    stmt = select(func.count(User.id)).where(User.role == UserRole.MERCHANT_OWNER, *conditions)
    return int(db.execute(stmt).scalar_one() or 0)


def _count_for_date(db: Session, model, column, day: date, *conditions) -> int:
    stmt = select(func.count()).select_from(model).where(
        func.date(column) == day,
        *conditions,
    )
    return int(db.execute(stmt).scalar_one() or 0)


def get_dashboard(db: Session) -> dict[str, Any]:
    """Statistiques réelles de la plateforme, sans aucune donnée fictive."""
    days = _last_days(7)
    today = days[-1]
    week_start = days[0]

    merchant_conditions = (User.role == UserRole.MERCHANT_OWNER,)
    total_merchants = _merchant_count(db)
    active_merchants = _merchant_count(db, User.is_active.is_(True))
    suspended_merchants = _merchant_count(db, User.is_active.is_(False))
    new_today = int(
        db.execute(
            select(func.count(User.id)).where(
                *merchant_conditions,
                func.date(User.created_at) == today,
            )
        ).scalar_one()
        or 0
    )
    new_week = int(
        db.execute(
            select(func.count(User.id)).where(
                *merchant_conditions,
                func.date(User.created_at) >= week_start,
            )
        ).scalar_one()
        or 0
    )
    businesses = int(db.execute(select(func.count(Business.id))).scalar_one() or 0)
    transactions = int(db.execute(select(func.count(Transaction.id))).scalar_one() or 0)
    conversations = int(db.execute(select(func.count(Conversation.id))).scalar_one() or 0)
    closes = int(db.execute(select(func.count(DailyAccountClose.id))).scalar_one() or 0)
    incomplete_closes = int(
        db.execute(
            select(func.count(DailyAccountClose.id)).where(DailyAccountClose.status != "closed")
        ).scalar_one()
        or 0
    )

    cutoff = datetime.now(timezone.utc) - timedelta(days=1)
    webhook_errors = int(
        db.execute(
            select(func.count(WebhookEvent.id)).where(
                WebhookEvent.status.in_(["failed", "error"]),
                WebhookEvent.received_at >= cutoff,
            )
        ).scalar_one()
        or 0
    )
    message_errors = int(
        db.execute(
            select(func.count(Message.id)).where(
                Message.status == "failed",
                Message.created_at >= cutoff,
            )
        ).scalar_one()
        or 0
    )

    registrations = [
        {
            "date": day.isoformat(),
            "count": _count_for_date(db, User, User.created_at, day, User.role == UserRole.MERCHANT_OWNER),
        }
        for day in days
    ]
    activity = [
        {
            "date": day.isoformat(),
            "count": _count_for_date(db, Transaction, Transaction.occurred_at, day),
        }
        for day in days
    ]
    type_rows = db.execute(
        select(Transaction.type, func.count(Transaction.id)).group_by(Transaction.type)
    ).all()
    transactions_by_type = [
        {"type": row[0].value if hasattr(row[0], "value") else str(row[0]), "count": int(row[1])}
        for row in type_rows
    ]
    whatsapp_count = int(
        db.execute(
            select(func.count(Transaction.id)).where(Transaction.source_message_id.is_not(None))
        ).scalar_one()
        or 0
    )
    channels = [
        {"channel": "whatsapp", "count": whatsapp_count},
        {"channel": "web", "count": max(0, transactions - whatsapp_count)},
    ]

    return {
        "totals": {
            "merchants": total_merchants,
            "active_accounts": active_merchants,
            "suspended_accounts": suspended_merchants,
            "businesses": businesses,
            "new_today": new_today,
            "new_this_week": new_week,
            "transactions": transactions,
            "conversations": conversations,
            "closes": closes,
            "incomplete_closes": incomplete_closes,
            "recent_errors": webhook_errors + message_errors,
        },
        "series": {
            "registrations_7d": registrations,
            "activity_7d": activity,
            "users_by_status": [
                {"status": "active", "count": active_merchants},
                {"status": "suspended", "count": suspended_merchants},
            ],
            "transactions_by_type": transactions_by_type,
            "channels": channels,
        },
    }
