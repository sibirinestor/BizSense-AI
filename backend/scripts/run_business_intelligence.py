"""Tâche idempotente de copilote de gestion.

À exécuter par cron (ex. toutes les 15 minutes) :

    python scripts/run_business_intelligence.py

La commande est idempotente : les rapports uniques et les déduplication keys
empêchent les doublons même après redémarrage ou exécution répétée.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, time

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.merchant import Business
from app.services.business_intelligence_service import (
    generate_alerts,
    generate_daily_report,
    generate_monthly_report,
    generate_weekly_report,
)
from app.services.financial_calendar import business_now, business_today
from app.services.notification_service import _preferences_or_create


def _parse_now(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _time_at_least(now_local: datetime, hhmm: str) -> bool:
    try:
        hour, minute = (int(part) for part in hhmm.split(":"))
    except (ValueError, TypeError):
        return True
    return now_local.timetz().replace(tzinfo=None) >= time(hour, minute)


def run(now: datetime | None = None, business_id: str | None = None) -> dict[str, int]:
    db = SessionLocal()
    stats = {"businesses": 0, "daily": 0, "weekly": 0, "monthly": 0, "alerts": 0}
    try:
        query = db.query(Business)
        if business_id:
            query = query.filter(Business.id == business_id)
        businesses = query.all()
        for business in businesses:
            stats["businesses"] += 1
            current = now or business_now(business)
            today = business_today(business) if now is None else current.date()
            prefs = _preferences_or_create(db, business.id)
            report_date = today

            if prefs.daily_report_enabled and _time_at_least(current, prefs.daily_report_time):
                generate_daily_report(db, business.id, report_date, current)
                stats["daily"] += 1
            generate_alerts(db, business.id, report_date, current)
            stats["alerts"] += 1

            if (
                prefs.weekly_report_enabled
                and current.weekday() == 0
                and _time_at_least(current, prefs.weekly_report_time)
            ):
                generate_weekly_report(db, business.id, None, current)
                stats["weekly"] += 1

            if (
                prefs.monthly_report_enabled
                and today.day == 1
                and _time_at_least(current, prefs.monthly_report_time)
            ):
                generate_monthly_report(db, business.id, None, current)
                stats["monthly"] += 1
        db.commit()
    finally:
        db.close()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--now", help="ISO datetime for deterministic runs")
    parser.add_argument("--business-id", help="Limit to one business")
    args = parser.parse_args()
    stats = run(_parse_now(args.now), args.business_id)
    print(stats)


if __name__ == "__main__":
    main()
