from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.merchant import User
from app.services.authorization_service import resolve_business_id
from app.services.weekly_summary_service import WeeklySummary, build_weekly_summary

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/weekly-summary", response_model=WeeklySummary)
def weekly_summary(
    week_start: date | None = Query(default=None),
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> WeeklySummary:
    resolved = resolve_business_id(db, current_user, business_id)
    try:
        return build_weekly_summary(db, business_id=resolved, week_start=week_start)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
