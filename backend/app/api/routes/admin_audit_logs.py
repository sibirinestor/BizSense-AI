from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.rbac import Permission
from app.models.audit import AuditLog
from app.services.admin_query_service import paginate, pagination_meta
from app.services.audit_redaction import sanitize_audit_metadata

# Alias conservé pour compatibilité avec les tests B3 existants.
_safe_metadata = sanitize_audit_metadata

router = APIRouter(prefix="/api/admin/audit-logs", tags=["admin-audit"])


def _log_dict(log: AuditLog) -> dict[str, Any]:
    return {
        "id": log.id,
        "business_id": log.business_id,
        "actor_user_id": log.actor_user_id,
        "actor_role": log.actor_role,
        "action": log.action,
        "resource_type": log.resource_type,
        "resource_id": log.resource_id,
        "status": log.status,
        "metadata": _safe_metadata(log.metadata_json),
        "ip_address": log.ip_address,
        "created_at": log.created_at.isoformat() if log.created_at else None,
    }


@router.get("")
def list_audit_logs(
    action: str | None = None,
    actor_role: str | None = None,
    resource_type: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 25,
    _admin=Depends(require_admin_permission(Permission.ADMIN_AUDIT_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))
    if actor_role:
        stmt = stmt.where(AuditLog.actor_role == actor_role)
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
    if status_filter:
        stmt = stmt.where(AuditLog.status == status_filter)
    if date_from is not None:
        stmt = stmt.where(func.date(AuditLog.created_at) >= date_from)
    if date_to is not None:
        stmt = stmt.where(func.date(AuditLog.created_at) <= date_to)
    stmt = stmt.order_by(AuditLog.created_at.desc())

    logs, total = paginate(db, stmt, page, page_size)
    return {
        "items": [_log_dict(log) for log in logs],
        "pagination": pagination_meta(page, page_size, total),
    }
