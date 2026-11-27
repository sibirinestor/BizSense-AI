from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select


def paginate(db: Session, stmt: Select, page: int, page_size: int) -> tuple[list, int]:
    """Return (rows, total) for an admin listing query."""
    page = max(1, int(page))
    page_size = min(100, max(1, int(page_size)))
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one() or 0)
    rows = db.execute(stmt.offset((page - 1) * page_size).limit(page_size)).scalars().all()
    return list(rows), total


def pagination_meta(page: int, page_size: int, total: int) -> dict[str, int]:
    page = max(1, int(page))
    page_size = min(100, max(1, int(page_size)))
    return {
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": max(1, (total + page_size - 1) // page_size),
    }
