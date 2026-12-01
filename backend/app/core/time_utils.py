from datetime import datetime, timezone


def as_utc(value: datetime | None) -> datetime | None:
    """Normalise une date lue depuis SQLite (naïve) ou PostgreSQL (aware)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
