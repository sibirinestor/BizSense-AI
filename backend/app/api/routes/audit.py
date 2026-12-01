from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.audit import AuditLog
from app.models.merchant import User
from app.schemas.audit import AuditLogRead
from app.services.audit_redaction import sanitize_audit_metadata
from app.services.authorization_service import scope_to_authorized_businesses

router = APIRouter(prefix="/api/audit", tags=["audit"])


def _to_read(log: AuditLog) -> AuditLogRead:
    metadata = sanitize_audit_metadata(log.metadata_json)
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
    stmt = scope_to_authorized_businesses(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit),
        model=AuditLog,
        db=db,
        user=current_user,
        business_id=business_id,
    )
    if stmt is None:
        return []
    return [_to_read(log) for log in db.execute(stmt).scalars().all()]
