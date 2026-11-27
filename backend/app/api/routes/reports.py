from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.merchant import User
from app.services.authorization_service import get_user_business_ids, require_business_access
from app.services.weekly_summary_service import WeeklySummary, build_weekly_summary

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _resolve_business_id(db: Session, current_user: User, business_id: str | None) -> str:
    if business_id:
        require_business_access(db, current_user, business_id)
        return business_id
    business_ids = get_user_business_ids(db, current_user)
    if not business_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business_ids[0]


@router.get("/weekly-summary", response_model=WeeklySummary)
def weekly_summary(
    week_start: date | None = Query(default=None),
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> WeeklySummary:
    resolved = _resolve_business_id(db, current_user, business_id)
    try:
        return build_weekly_summary(db, business_id=resolved, week_start=week_start)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
