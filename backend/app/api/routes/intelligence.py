from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_permission
from app.services.authorization_service import resolve_business_id as _resolve_business_id
from app.core.rbac import Permission
from app.services import business_membership_service as teamSvc
from app.models.intelligence import BusinessNotification, BusinessReport
from app.schemas.intelligence import (
    NotificationList,
    NotificationPreferenceRead,
    NotificationPreferenceUpdate,
    NotificationRead,
    PeriodReport,
    StoredReportRead,
)
from app.services.business_intelligence_service import (
    generate_alerts,
    generate_daily_report,
    generate_monthly_report,
    generate_weekly_report,
    get_daily_report,
    get_monthly_report,
    get_weekly_report,
    list_stored_reports,
)
from app.services.notification_monitoring import get_notification_metrics
from app.services.notification_service import (
    dismiss,
    get_preferences,
    list_notifications,
    mark_all_read,
    mark_read,
    update_preferences,
)

router = APIRouter(prefix="/intelligence", tags=["intelligence"])


@router.get("/notifications", response_model=NotificationList)
def get_notifications(
    unread_only: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
    request: Request = None,
):
    business_id = _resolve_business_id(db, current_user, None)
    return list_notifications(db, business_id, unread_only=unread_only, limit=limit)


@router.patch("/notifications/{notification_id}/read", response_model=NotificationRead)
def read_notification(
    notification_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    item = mark_read(db, business_id, notification_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Notification introuvable.")
    return item


@router.post("/notifications/read-all")
def read_all_notifications(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    count = mark_all_read(db, business_id)
    return {"updated": count}


@router.delete("/notifications/{notification_id}")
def delete_notification(
    notification_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    ok = dismiss(db, business_id, notification_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Notification introuvable.")
    return {"dismissed": True}


@router.get("/notifications/preferences", response_model=NotificationPreferenceRead)
def get_notification_preferences(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    return get_preferences(db, business_id)


@router.get("/notifications/monitoring")
def get_notification_monitoring(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    # Les métriques opérationnelles sont globales, mais l'accès reste authentifié.
    return get_notification_metrics(db)


@router.put("/notifications/preferences", response_model=NotificationPreferenceRead)
def put_notification_preferences(
    payload: NotificationPreferenceUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_WRITE)),
    business_id: str | None = Query(None),
):
    resolved = _resolve_business_id(db, current_user, business_id)
    business_id = resolved
    # §7 : une écriture exige FINANCE_WRITE au niveau commerce. Les rôles
    # d’adhésion (VIEWER lecture seule) passent par has_membership_permission
    # ; les fondateurs sont reconnus owner implicitement. Le garde global
    # ci-dessus reste en défense en profondeur (MERCHANT_OWNER plateforme).
    from app.models.merchant import Business

    biz = db.get(Business, business_id)
    if biz is not None and not teamSvc.has_membership_permission(
        db, business=biz, user=current_user, permission=Permission.FINANCE_WRITE
    ):
        raise HTTPException(status_code=403, detail="Permission denied")
    return update_preferences(db, business_id, payload)


@router.get("/reports/daily")
def get_daily(
    report_date: date | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    return get_daily_report(db, business_id, report_date)


@router.post("/reports/daily/generate")
def post_daily(
    report_date: date | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    report = generate_daily_report(db, business_id, report_date)
    generate_alerts(db, business_id, report.report_date)
    return report


@router.get("/reports/weekly")
def get_weekly(
    week_start: date | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    return get_weekly_report(db, business_id, week_start)


@router.post("/reports/weekly/generate")
def post_weekly(
    week_start: date | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    return generate_weekly_report(db, business_id, week_start)


@router.get("/reports/monthly")
def get_monthly(
    month: date | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    return get_monthly_report(db, business_id, month)


@router.post("/reports/monthly/generate")
def post_monthly(
    month: date | None = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    return generate_monthly_report(db, business_id, month)


@router.get("/reports", response_model=list[StoredReportRead])
def get_reports(
    report_type: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    _=Depends(require_permission(Permission.FINANCE_READ)),
):
    business_id = _resolve_business_id(db, current_user, None)
    rows = list_stored_reports(db, business_id, report_type, limit)
    result = []
    for row in rows:
        try:
            payload = __import__("json").loads(row.payload_json or "{}")
        except Exception:
            payload = {}
        result.append(
            StoredReportRead(
                id=row.id,
                business_id=row.business_id,
                report_type=row.report_type,
                period_start=row.period_start,
                period_end=row.period_end,
                generated_at=row.generated_at,
                status=row.status,
                text=row.text,
                payload=payload,
            )
        )
    return result
