from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.ai.assistant_language import normalize_preferred_locale
from app.api.deps import get_current_admin_user, get_db, require_admin_permission
from app.core.rbac import Permission
from app.services.admin_permission_service import has_admin_permission
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.finance import Transaction
from app.models.merchant import Business, User, WhatsAppIdentity
from app.services.admin_pii import InvalidReason, clean_reason, mask_phone
from app.services.admin_query_service import paginate, pagination_meta
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin/merchants", tags=["admin-merchants"])


class MerchantStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(..., pattern="^(active|suspended)$")
    reason: str = Field(..., min_length=3, max_length=500)


class MerchantProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    preferred_locale: str | None = Field(default=None, min_length=2, max_length=8)


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def _last_activity(db: Session, user: User):
    return db.execute(
        select(func.max(Business.updated_at)).where(Business.owner_user_id == user.id)
    ).scalar_one_or_none()


def _operation_count(db: Session, user: User) -> int:
    return int(
        db.execute(
            select(func.count(Transaction.id)).where(
                Transaction.business_id.in_(
                    select(Business.id).where(Business.owner_user_id == user.id)
                )
            )
        ).scalar_one()
        or 0
    )


def _merchant_dict(db: Session, user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "phone_number": mask_phone(user.phone_number),
        "phone_e164": mask_phone(user.phone_e164),
        "phone_verified": user.phone_verified,
        "is_active": user.is_active,
        "is_verified": user.is_verified,
        "role": user.role.value if isinstance(user.role, UserRole) else str(user.role),
        "created_at": _iso(user.created_at),
        "last_activity_at": _iso(_last_activity(db, user)),
        "business_count": len(user.businesses),
        "operations_count": _operation_count(db, user),
    }


@router.get("")
def list_merchants(
    search: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 25,
    _admin=Depends(require_admin_permission(Permission.ADMIN_USER_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(User).where(User.role == UserRole.MERCHANT_OWNER)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                User.email.ilike(pattern),
                User.display_name.ilike(pattern),
                User.businesses.any(Business.name.ilike(pattern)),
            )
        )
    if status_filter in {"active", "suspended"}:
        stmt = stmt.where(User.is_active.is_(status_filter == "active"))
    if date_from is not None:
        stmt = stmt.where(func.date(User.created_at) >= date_from)
    if date_to is not None:
        stmt = stmt.where(func.date(User.created_at) <= date_to)
    stmt = stmt.order_by(User.created_at.desc()).distinct()

    users, total = paginate(db, stmt, page, page_size)
    return {
        "items": [_merchant_dict(db, user) for user in users],
        "pagination": pagination_meta(page, page_size, total),
    }


@router.get("/{user_id}")
def get_merchant(
    user_id: str,
    _admin=Depends(require_admin_permission(Permission.ADMIN_USER_READ)),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None or user.role != UserRole.MERCHANT_OWNER:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Merchant not found")
    data = _merchant_dict(db, user)
    data["businesses"] = [
        {
            "id": business.id,
            "name": business.name,
            "city": business.city,
            "currency": business.currency,
            "created_at": _iso(business.created_at),
        }
        for business in user.businesses
    ]
    data["whatsapp_identities"] = [
        {
            "id": identity.id,
            "wa_id_e164": mask_phone(identity.wa_id_e164),
            "display_phone_number": mask_phone(identity.display_phone_number),
            "verification_method": identity.verification_method,
            "verified_at": _iso(identity.verified_at),
            "business_id": identity.business_id,
        }
        for identity in db.execute(
            select(WhatsAppIdentity).where(WhatsAppIdentity.user_id == user.id)
        ).scalars().all()
    ]
    return data


@router.patch("/{user_id}/status")
def set_merchant_status(
    user_id: str,
    payload: MerchantStatusRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_USER_WRITE)),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None or user.role != UserRole.MERCHANT_OWNER:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Merchant not found")

    user.is_active = payload.status == "active"
    user.admin_token_version += 1
    user.auth_token_version += 1
    record_audit(
        db,
        action="admin.merchant.status_changed",
        resource_type="user",
        resource_id=user.id,
        actor=admin,
        request=request,
        metadata={"status": payload.status, "reason": payload.reason},
    )
    db.commit()
    return _merchant_dict(db, user)


@router.patch("/{user_id}")
def update_merchant_profile(
    user_id: str,
    payload: MerchantProfileRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_USER_WRITE)),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None or user.role != UserRole.MERCHANT_OWNER:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Merchant not found")
    changes = {}
    if payload.display_name is not None:
        user.display_name = payload.display_name.strip()
        changes["display_name"] = user.display_name
    if payload.preferred_locale is not None:
        # Même normalisation que l'API marchand : une valeur inconnue ne doit
        # pas être persistée puis interprétée silencieusement comme du français.
        locale = normalize_preferred_locale(payload.preferred_locale)
        if locale is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported locale. Use fr, en, ewe or mina.",
            )
        user.preferred_locale = locale
        changes["preferred_locale"] = locale
    if not changes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No allowed field to update")
    record_audit(
        db,
        action="admin.merchant.profile_updated",
        resource_type="user",
        resource_id=user.id,
        actor=admin,
        request=request,
        metadata={"fields": sorted(changes)},
    )
    db.commit()
    return _merchant_dict(db, user)


@router.get("/{user_id}/security-events")
def merchant_security_events(
    user_id: str,
    page: int = 1,
    page_size: int = 25,
    _admin=Depends(require_admin_permission(Permission.ADMIN_USER_READ)),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None or user.role != UserRole.MERCHANT_OWNER:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Merchant not found")
    stmt = (
        select(AuditLog)
        .where(AuditLog.actor_user_id == user.id)
        .order_by(AuditLog.created_at.desc())
    )
    logs, total = paginate(db, stmt, page, page_size)
    return {
        "items": [
            {
                "id": log.id,
                "action": log.action,
                "resource_type": log.resource_type,
                "resource_id": log.resource_id,
                "status": log.status,
                "created_at": _iso(log.created_at),
            }
            for log in logs
        ],
        "pagination": pagination_meta(page, page_size, total),
    }


@router.get("/{user_id}/phone")
def read_merchant_phone(
    user_id: str,
    request: Request,
    reason: str | None = Query(default=None, max_length=500, description="Motif de la consultation"),
    admin=Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Numéros complets : permission dédiée + motif obligatoire + audit."""
    try:
        cleaned_reason = clean_reason(reason)
    except InvalidReason as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    user = db.get(User, user_id)
    if user is None or user.role != UserRole.MERCHANT_OWNER:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Merchant not found")

    if not has_admin_permission(db, admin, Permission.ADMIN_PII_PHONE_READ):
        record_audit(
            db,
            action="admin.pii.phone.read",
            resource_type="user",
            resource_id=user.id,
            actor=admin,
            request=request,
            status="denied",
            metadata={"reason": "permission_denied", "target_user_id": user.id},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Phone number access requires admin:pii:phone:read permission",
        )

    identities = db.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.user_id == user.id)
    ).scalars().all()
    record_audit(
        db,
        action="admin.pii.phone.read",
        resource_type="user",
        resource_id=user.id,
        actor=admin,
        request=request,
        metadata={
            "reason": cleaned_reason,
            "target_user_id": user.id,
            "fields": ["phone_number", "phone_e164", "wa_id_e164", "display_phone_number"],
        },
    )
    db.commit()
    return {
        "user_id": user.id,
        "phone_number": user.phone_number,
        "phone_e164": user.phone_e164,
        "whatsapp_identities": [
            {
                "id": identity.id,
                "wa_id_e164": identity.wa_id_e164,
                "display_phone_number": identity.display_phone_number,
            }
            for identity in identities
        ],
    }


@router.get("/{user_id}/admin-actions")
def merchant_admin_actions(
    user_id: str,
    page: int = 1,
    page_size: int = 25,
    _admin=Depends(require_admin_permission(Permission.ADMIN_USER_READ)),
    db: Session = Depends(get_db),
):
    stmt = (
        select(AuditLog)
        .where(AuditLog.action.like("admin.%"), AuditLog.resource_id == user_id)
        .order_by(AuditLog.created_at.desc())
    )
    logs, total = paginate(db, stmt, page, page_size)
    return {
        "items": [
            {
                "id": log.id,
                "action": log.action,
                "actor_role": log.actor_role,
                "status": log.status,
                "created_at": _iso(log.created_at),
            }
            for log in logs
        ],
        "pagination": pagination_meta(page, page_size, total),
    }
