from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin_user, get_db, require_admin_permission
from app.core.rbac import Permission
from app.services.admin_permission_service import has_admin_permission
from app.services.admin_pii import InvalidReason, clean_reason, mask_phone
from app.models.enums import UserRole
from app.models.finance import Transaction
from app.models.merchant import Business, User, WhatsAppIdentity
from app.services.admin_query_service import paginate, pagination_meta
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin/businesses", tags=["admin-businesses"])


def _iso(value):
    return value.isoformat() if value is not None else None


def _transaction_count(db: Session, business_id: str) -> int:
    return int(
        db.execute(
            select(func.count(Transaction.id)).where(Transaction.business_id == business_id)
        ).scalar_one()
        or 0
    )


def _business_dict(db: Session, business: Business, owner: User) -> dict[str, Any]:
    identities = db.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.business_id == business.id)
    ).scalars().all()
    return {
        "id": business.id,
        "name": business.name,
        "owner_id": owner.id,
        "owner_email": owner.email,
        "owner_name": owner.display_name,
        "city": business.city,
        "timezone": business.timezone,
        "currency": business.currency,
        "created_at": _iso(business.created_at),
        "status": "active" if owner.is_active else "suspended",
        "transaction_count": _transaction_count(db, business.id),
        "whatsapp_identities": [
            {
                "id": identity.id,
                "wa_id_e164": mask_phone(identity.wa_id_e164),
                "display_phone_number": mask_phone(identity.display_phone_number),
                "verified_at": _iso(identity.verified_at),
            }
            for identity in identities
        ],
    }


@router.get("")
def list_businesses(
    search: str | None = None,
    city: str | None = None,
    page: int = 1,
    page_size: int = 25,
    _admin=Depends(require_admin_permission(Permission.ADMIN_BUSINESS_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(Business).join(User, User.id == Business.owner_user_id)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(Business.name.ilike(pattern), User.email.ilike(pattern), User.display_name.ilike(pattern))
        )
    if city:
        stmt = stmt.where(Business.city.ilike(f"%{city.strip()}%"))
    stmt = stmt.order_by(Business.created_at.desc())
    businesses, total = paginate(db, stmt, page, page_size)
    items = []
    for business in businesses:
        owner = db.get(User, business.owner_user_id)
        if owner is not None:
            items.append(_business_dict(db, business, owner))
    return {"items": items, "pagination": pagination_meta(page, page_size, total)}


@router.get("/{business_id}")
def get_business(
    business_id: str,
    _admin=Depends(require_admin_permission(Permission.ADMIN_BUSINESS_READ)),
    db: Session = Depends(get_db),
):
    business = db.get(Business, business_id)
    if business is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    owner = db.get(User, business.owner_user_id)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found")
    data = _business_dict(db, business, owner)
    data["owner_role"] = owner.role.value if isinstance(owner.role, UserRole) else str(owner.role)
    return data


@router.get("/{business_id}/phone")
def read_business_phone(
    business_id: str,
    request: Request,
    reason: str | None = Query(default=None, max_length=500, description="Motif de la consultation"),
    admin=Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Numéros complets d’un commerce : permission dédiée et motif audité."""
    try:
        cleaned_reason = clean_reason(reason)
    except InvalidReason as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    business = db.get(Business, business_id)
    if business is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    owner = db.get(User, business.owner_user_id)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found")

    if not has_admin_permission(db, admin, Permission.ADMIN_PII_PHONE_READ):
        record_audit(
            db,
            action="admin.pii.phone.read",
            resource_type="business",
            resource_id=business.id,
            actor=admin,
            request=request,
            status="denied",
            metadata={"reason": "permission_denied", "target_business_id": business.id},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Phone number access requires admin:pii:phone:read permission",
        )

    identities = db.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.business_id == business.id)
    ).scalars().all()
    record_audit(
        db,
        action="admin.pii.phone.read",
        resource_type="business",
        resource_id=business.id,
        actor=admin,
        request=request,
        metadata={
            "reason": cleaned_reason,
            "target_business_id": business.id,
            "target_user_id": owner.id,
            "fields": ["phone_number", "phone_e164", "wa_id_e164", "display_phone_number"],
        },
    )
    db.commit()
    return {
        "business_id": business.id,
        "user_id": owner.id,
        "phone_number": owner.phone_number,
        "phone_e164": owner.phone_e164,
        "whatsapp_identities": [
            {
                "id": identity.id,
                "wa_id_e164": identity.wa_id_e164,
                "display_phone_number": identity.display_phone_number,
            }
            for identity in identities
        ],
    }
