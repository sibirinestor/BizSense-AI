import time

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.rbac import Permission
from app.services.admin_ai_usage_service import get_ai_usage_summary
from app.services.admin_analytics_service import (
    get_ai_analysis,
    get_financial_activity,
    get_incidents,
    get_language_stats,
)
from app.services.admin_supervision_service import get_dashboard
from app.services.schema_compat import check_schema_compatibility

router = APIRouter(prefix="/api/admin", tags=["admin-dashboard"])


@router.get("/dashboard")
def admin_dashboard(
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    return get_dashboard(db)


@router.get("/monitoring")
def admin_monitoring(
    _admin=Depends(require_admin_permission(Permission.ADMIN_INTEGRATION_READ)),
    db: Session = Depends(get_db),
):
    """Métriques réellement mesurables par l'API, sans donnée simulée."""
    started = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        database_ok = True
    except Exception:
        database_ok = False
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    schema = check_schema_compatibility()
    return {
        "database": {"ok": database_ok, "latency_ms": latency_ms},
        "schema": {"ok": schema.ok, "status": schema.status},
        "unavailable_metrics": [
            "cpu_usage",
            "memory_usage",
            "http_average_latency",
            "sql_average_latency",
            "background_jobs",
            "last_backup",
        ],
    }


@router.get("/analytics/financial")
def admin_financial_activity(
    days: int = Query(default=30, ge=1, le=365),
    _admin=Depends(require_admin_permission(Permission.ADMIN_TRANSACTION_READ)),
    db: Session = Depends(get_db),
):
    return get_financial_activity(db, days)


@router.get("/analytics/ai")
def admin_ai_analysis(
    days: int = Query(default=30, ge=1, le=365),
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    return get_ai_analysis(db, days)


@router.get("/analytics/ai-usage")
def admin_ai_usage(
    days: int = Query(default=30, ge=1, le=365),
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    return get_ai_usage_summary(db, days)


@router.get("/analytics/languages")
def admin_language_stats(
    days: int = Query(default=30, ge=1, le=365),
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    return get_language_stats(db, days)


@router.get("/analytics/incidents")
def admin_incidents(
    hours: int = Query(default=72, ge=1, le=720),
    _admin=Depends(require_admin_permission(Permission.ADMIN_AUDIT_READ)),
    db: Session = Depends(get_db),
):
    return get_incidents(db, hours)
