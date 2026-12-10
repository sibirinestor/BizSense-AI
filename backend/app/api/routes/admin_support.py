from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_any_permission, require_admin_permission
from app.core.rbac import Permission
from app.models.enums import UserRole
from app.models.merchant import Business, User
from app.models.support import SupportTicket, SupportTicketComment
from app.services.admin_query_service import paginate, pagination_meta
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin/support", tags=["admin-support"])

STATUSES = ("open", "in_progress", "resolved")
PRIORITIES = ("low", "normal", "high", "urgent")


def _ticket_dict(db: Session, ticket: SupportTicket) -> dict:
    comments = db.execute(
        select(SupportTicketComment)
        .where(SupportTicketComment.ticket_id == ticket.id)
        .order_by(SupportTicketComment.created_at.asc())
    ).scalars().all()
    return {
        "id": ticket.id,
        "business_id": ticket.business_id,
        "created_by_user_id": ticket.created_by_user_id,
        "assigned_admin_id": ticket.assigned_admin_id,
        "subject": ticket.subject,
        "body": ticket.body,
        "priority": ticket.priority,
        "status": ticket.status,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
        "resolved_at": ticket.resolved_at.isoformat() if ticket.resolved_at else None,
        "comments": [
            {
                "id": comment.id,
                "author_user_id": comment.author_user_id,
                "body": comment.body,
                "created_at": comment.created_at.isoformat() if comment.created_at else None,
            }
            for comment in comments
        ],
    }


def _validate_business(db: Session, business_id: str | None) -> None:
    """Un ticket ne peut référencer que None ou un commerce existant (Lot F §10)."""
    if business_id is None:
        return
    if db.get(Business, business_id) is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Commerce introuvable")


def _validate_assignee(db: Session, user_id: str | None) -> None:
    """L'assigné doit être un compte plateforme actif (pas un marchand, pas un inactif)."""
    if user_id is None:
        return
    target = db.get(User, user_id)
    if (
        target is None
        or not target.is_active
        or (target.role.value if isinstance(target.role, UserRole) else str(target.role))
        in {UserRole.MERCHANT_OWNER.value, "merchant_owner"}
    ):
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Assigné invalide")


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_id: str | None = Field(default=None, max_length=36)
    subject: str = Field(..., min_length=3, max_length=160)
    body: str = Field(..., min_length=3, max_length=5000)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"


class TicketUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["open", "in_progress", "resolved"] | None = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    assigned_admin_id: str | None = Field(default=None, max_length=36)


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(..., min_length=1, max_length=5000)


@router.get("/tickets")
def list_tickets(
    status: str | None = None,
    priority: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _admin=Depends(require_admin_permission(Permission.ADMIN_USER_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(SupportTicket)
    if status in STATUSES:
        stmt = stmt.where(SupportTicket.status == status)
    if priority in PRIORITIES:
        stmt = stmt.where(SupportTicket.priority == priority)
    stmt = stmt.order_by(SupportTicket.created_at.desc())
    rows, total = paginate(db, stmt, page, page_size)
    return {
        "items": [_ticket_dict(db, row) for row in rows],
        "pagination": pagination_meta(page, page_size, total),
    }


@router.post("/tickets", status_code=201)
def create_ticket(
    payload: TicketCreate,
    request: Request,
    admin=Depends(require_admin_any_permission((Permission.ADMIN_SUPPORT_MANAGE, Permission.ADMIN_USER_WRITE))),
    db: Session = Depends(get_db),
):
    _validate_business(db, payload.business_id)
    ticket = SupportTicket(
        business_id=payload.business_id,
        created_by_user_id=admin.id,
        assigned_admin_id=admin.id,
        subject=payload.subject.strip(),
        body=payload.body.strip(),
        priority=payload.priority,
        status="open",
    )
    db.add(ticket)
    db.flush()
    record_audit(
        db,
        action="admin.support.ticket_created",
        resource_type="support_ticket",
        resource_id=ticket.id,
        actor=admin,
        request=request,
        metadata={"priority": ticket.priority, "business_id": ticket.business_id},
    )
    db.commit()
    db.refresh(ticket)
    return _ticket_dict(db, ticket)


@router.patch("/tickets/{ticket_id}")
def update_ticket(
    ticket_id: str,
    payload: TicketUpdate,
    request: Request,
    admin=Depends(require_admin_any_permission((Permission.ADMIN_SUPPORT_MANAGE, Permission.ADMIN_USER_WRITE))),
    db: Session = Depends(get_db),
):
    ticket = db.get(SupportTicket, ticket_id)
    if ticket is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Ticket introuvable")
    changes = {}
    if payload.assigned_admin_id is not None:
        _validate_assignee(db, payload.assigned_admin_id)
    for field in ("status", "priority", "assigned_admin_id"):
        value = getattr(payload, field)
        if value is not None:
            setattr(ticket, field, value)
            changes[field] = value
    if not changes:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Aucune modification")
    if ticket.status == "resolved" and ticket.resolved_at is None:
        ticket.resolved_at = datetime.now(timezone.utc)
    db.flush()
    record_audit(
        db,
        action="admin.support.ticket_updated",
        resource_type="support_ticket",
        resource_id=ticket.id,
        actor=admin,
        request=request,
        metadata={"changes": changes},
    )
    db.commit()
    db.refresh(ticket)
    return _ticket_dict(db, ticket)


@router.post("/tickets/{ticket_id}/comments", status_code=201)
def add_comment(
    ticket_id: str,
    payload: CommentCreate,
    request: Request,
    admin=Depends(require_admin_any_permission((Permission.ADMIN_SUPPORT_MANAGE, Permission.ADMIN_USER_WRITE))),
    db: Session = Depends(get_db),
):
    from fastapi import HTTPException
    ticket = db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket introuvable")
    comment = SupportTicketComment(
        ticket_id=ticket.id,
        author_user_id=admin.id,
        body=payload.body.strip(),
    )
    db.add(comment)
    db.flush()
    record_audit(
        db,
        action="admin.support.comment_added",
        resource_type="support_ticket",
        resource_id=ticket.id,
        actor=admin,
        request=request,
        metadata={"ticket_id": ticket.id},
    )
    db.commit()
    db.refresh(comment)
    return {
        "id": comment.id,
        "author_user_id": comment.author_user_id,
        "body": comment.body,
        "created_at": comment.created_at.isoformat() if comment.created_at else None,
    }
