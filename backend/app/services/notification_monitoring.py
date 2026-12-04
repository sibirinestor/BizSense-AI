from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.intelligence import JobRun, NotificationDelivery
from app.services.financial_calendar import business_now


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def get_notification_metrics(db: Session) -> dict[str, Any]:
    now = business_now(None)
    counts: dict[str, int] = {}
    for status, count in db.execute(
        select(NotificationDelivery.status, func.count(NotificationDelivery.id)).group_by(NotificationDelivery.status)
    ).all():
        counts[str(status)] = int(count or 0)

    pending_rows = list(
        db.execute(
            select(NotificationDelivery).where(NotificationDelivery.status == "pending")
        ).scalars().all()
    )
    processing_rows = list(
        db.execute(
            select(NotificationDelivery).where(NotificationDelivery.status == "processing")
        ).scalars().all()
    )

    def _age(rows):
        ages = []
        for row in rows:
            ref = row.next_attempt_at or row.attempted_at or row.started_at
            ref_utc = _as_utc(ref)
            if ref_utc is not None:
                ages.append((now - ref_utc).total_seconds())
        return max(ages) if ages else None

    job_runs = []
    for run in db.execute(select(JobRun).order_by(JobRun.job_name.asc())).scalars().all():
        job_runs.append(
            {
                "job_name": run.job_name,
                "last_started_at": run.last_started_at,
                "last_finished_at": run.last_finished_at,
                "last_status": run.last_status,
                "last_error": run.last_error,
                "details": _safe_json(run.details_json),
            }
        )

    oldest_pending_age = _age(pending_rows)
    oldest_processing_age = _age(processing_rows)

    return {
        "generated_at": now,
        "counts": {
            "pending": counts.get("pending", 0),
            "processing": counts.get("processing", 0),
            "delivered": counts.get("delivered", 0),
            "failed": counts.get("failed", 0),
            "skipped": counts.get("skipped", 0),
            "deferred": counts.get("deferred", 0),
        },
        "max_attempts_exhausted": int(
            db.execute(
                select(func.count(NotificationDelivery.id)).where(
                    NotificationDelivery.attempt_count >= NotificationDelivery.max_attempts,
                    NotificationDelivery.status == "failed",
                )
            ).scalar()
            or 0
        ),
        "oldest_pending_age_seconds": oldest_pending_age,
        "oldest_processing_age_seconds": oldest_processing_age,
        "job_runs": job_runs,
    }


def _safe_json(value: str | None) -> dict:
    import json

    if not value:
        return {}
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
