import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.audit import AuditLog
from app.models.merchant import User
from app.schemas.audit import AuditLogRead
from app.services.authorization_service import get_user_business_ids, require_business_access

router = APIRouter(prefix="/api/audit", tags=["audit"])


def _to_read(log: AuditLog) -> AuditLogRead:
    try:
        metadata = json.loads(log.metadata_json or "{}")
    except (TypeError, ValueError):
        metadata = {}
    return AuditLogRead(
        id=log.id,
        business_id=log.business_id,
        actor_user_id=log.actor_user_id,
        actor_role=log.actor_role,
        action=log.action,
        resource_type=log.resource_type,
        resource_id=log.resource_id,
        status=log.status,
        ip_address=log.ip_address,
        user_agent=log.user_agent,
        metadata=metadata if isinstance(metadata, dict) else {},
        created_at=log.created_at,
    )


@router.get("", response_model=list[AuditLogRead])
def list_audit_logs(
    business_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.AUDIT_READ)),
) -> list[AuditLogRead]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if business_id:
        require_business_access(db, current_user, business_id)
        stmt = stmt.where(AuditLog.business_id == business_id)
    else:
        business_ids = get_user_business_ids(db, current_user)
        if not business_ids:
            return []
        stmt = stmt.where(AuditLog.business_id.in_(business_ids))
    return [_to_read(log) for log in db.execute(stmt).scalars().all()]
