"""Bornes financières dans le fuseau métier de la boutique.

Toutes les journées, semaines et clôtures financières utilisent ce module.
Le fuseau par défaut est ``Africa/Lome`` ; le fuseau déclaré sur le commerce
est utilisé lorsqu'il est valide. Les données historiques ne sont pas
réécrites : seules les comparaisons ``as_of`` utilisent ces bornes.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import get_settings

DEFAULT_FINANCIAL_TIMEZONE = "Africa/Lome"


def business_timezone(business=None):
    """Retourne le ZoneInfo du commerce, avec repli sûr sur Africa/Lome."""
    configured = getattr(business, "timezone", None) or get_settings().default_timezone
    name = str(configured or DEFAULT_FINANCIAL_TIMEZONE)
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return ZoneInfo(DEFAULT_FINANCIAL_TIMEZONE)


def business_now(business=None) -> datetime:
    return datetime.now(business_timezone(business))


def business_today(business=None) -> date:
    return business_now(business).date()


def start_of_day(value: date, business=None) -> datetime:
    return datetime.combine(value, time.min, tzinfo=business_timezone(business))


def end_of_day(value: date, business=None) -> datetime:
    return datetime.combine(value, time.max, tzinfo=business_timezone(business))


def week_bounds(anchor: date | None = None, business=None) -> tuple[date, date]:
    """Semaine financière lundi → dimanche dans le fuseau du commerce."""
    day = anchor or business_today(business)
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=6)
