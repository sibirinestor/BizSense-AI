"""Lot 1 — fuseau financier Africa/Lome et contrat argent attendu."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.services.financial_calendar import (
    business_timezone,
    end_of_day,
    start_of_day,
    week_bounds,
)
from app.services.weekly_summary_service import week_bounds as summary_week_bounds


class _Business:
    timezone = "Africa/Lome"


def test_financial_timezone_defaults_to_africa_lome():
    assert business_timezone(None) == ZoneInfo("Africa/Lome")
    assert business_timezone(_Business()) == ZoneInfo("Africa/Lome")


def test_day_bounds_use_business_timezone():
    business = _Business()
    day = date(2026, 11, 15)
    start = start_of_day(day, business)
    end = end_of_day(day, business)

    assert start.utcoffset() == timedelta(0)
    assert end.utcoffset() == timedelta(0)
    assert start.isoformat() == "2026-11-15T00:00:00+00:00"
    assert end.date() == day


def test_week_bounds_are_monday_to_sunday_in_business_timezone():
    business = _Business()
    # Dimanche 15 novembre 2026 -> semaine 09–15 novembre.
    assert week_bounds(date(2026, 11, 15), business) == (
        date(2026, 11, 9),
        date(2026, 11, 15),
    )
    # Lundi 16 novembre -> semaine 16–22 novembre.
    assert week_bounds(date(2026, 11, 16), business) == (
        date(2026, 11, 16),
        date(2026, 11, 22),
    )
    assert summary_week_bounds(date(2026, 11, 15), business) == week_bounds(
        date(2026, 11, 15), business
    )


def test_business_now_is_timezone_aware_and_utc_compatible():
    from app.services.financial_calendar import business_now

    now = business_now(_Business())
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)
    assert abs((now - datetime.now(timezone.utc)).total_seconds()) < 5
