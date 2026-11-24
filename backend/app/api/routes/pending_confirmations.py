import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db
from app.models.finance import PendingConfirmation
from app.models.merchant import User
from app.schemas.transaction import PendingConfirmationRead
from app.services.authorization_service import get_user_business_ids, require_business_access, require_resource_business_access

router = APIRouter(prefix="/api/pending-confirmations", tags=["pending-confirmations"])


def _to_read(pending: PendingConfirmation) -> PendingConfirmationRead:
    data = {
        "id": pending.id,
        "business_id": pending.business_id,
        "conversation_id": pending.conversation_id,
        "kind": pending.kind,
        "status": pending.status,
        "payload": json.loads(pending.payload) if pending.payload else {},
        "confirmation_prompt": pending.confirmation_prompt,
        "expires_at": pending.expires_at,
        "resolved_at": pending.resolved_at,
        "created_at": pending.created_at,
    }
    return PendingConfirmationRead.model_validate(data)


@router.get("", response_model=list[PendingConfirmationRead])
def list_pending_confirmations(
    business_id: str | None = None,
    conversation_id: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> list[PendingConfirmationRead]:
    stmt = select(PendingConfirmation).order_by(PendingConfirmation.created_at.desc())
    if business_id:
        require_business_access(db, current_user, business_id)
        stmt = stmt.where(PendingConfirmation.business_id == business_id)
    else:
        business_ids = get_user_business_ids(db, current_user)
        if not business_ids:
            return []
        stmt = stmt.where(PendingConfirmation.business_id.in_(business_ids))
    if conversation_id:
        stmt = stmt.where(PendingConfirmation.conversation_id == conversation_id)
    if status:
        stmt = stmt.where(PendingConfirmation.status == status)
    pendings = db.execute(stmt).scalars().all()
    return [_to_read(p) for p in pendings]


@router.get("/{pending_id}", response_model=PendingConfirmationRead)
def get_pending_confirmation(
    pending_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> PendingConfirmationRead:
    pending = db.get(PendingConfirmation, pending_id)
    if pending is None:
        raise HTTPException(status_code=404, detail="Pending confirmation not found")
    require_resource_business_access(db, current_user, pending.business_id)
    return _to_read(pending)
