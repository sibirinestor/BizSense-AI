"""Nouvelle console Super Admin (objectif du chantier) — endpoints réels.

- Plans d'abonnement configurables sans code (SubscriptionPlan).
- Abonnements par entreprise (source manual/trial/comp ; jamais "paid").
- Annonces plateforme (PlatformAnnouncement) — aucun envoi externe.
- Facturation: statut honnête (pas de prestataire) — aucun paiement simulé.
- Exports CSV backend (agrégats, sans PII), audits des actions sensibles.
Chaque endpoint exige une permission admin_* côté backend; les écritures sont
non délégables (ADMIN_SUBSCRIPTION_WRITE / ADMIN_CONTENT_WRITE / ADMIN_SETTINGS_WRITE)
et journalisées via `record_audit`, y compris les refus.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.rbac import Permission
from app.models.admin_extra import BusinessSubscription, PlatformAnnouncement, SubscriptionPlan
from app.models.enums import UserRole
from app.models.merchant import Business, User
from app.services.admin_query_service import paginate, pagination_meta
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin", tags=["admin-superadmin"])

PERIODS = {"monthly", "quarterly", "yearly", "one_time"}
STATUSES = {"trial", "active", "past_due", "expired", "cancelled", "suspended"}
SOURCES = {"manual", "trial", "comp"}
LIMIT_KEYS = {
    "max_transactions", "max_ai_messages", "max_voice_messages",
    "max_users", "max_businesses", "max_storage_mb", "history_days",
}


def _clean_limits(raw: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not isinstance(raw, dict):
        return out
    for k in LIMIT_KEYS:
        v = raw.get(k)
        if v is None or v == "":
            out[k] = None
        elif isinstance(v, bool):
            continue
        elif isinstance(v, (int, float)) and v >= 0:
            out[k] = int(v)
    return out


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(default="", max_length=64)
    name: str = Field(default="", max_length=80)
    price_xof: int = Field(default=0, ge=0)
    period: str = Field(default="monthly", max_length=16)
    is_active: bool = True
    limits: dict[str, Any] | None = None
    features: list[str] | None = None
    description: str = Field(default="", max_length=1000)
    trial_days: int = Field(default=0, ge=0, le=365)


class SubscriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business_id: str = Field(..., min_length=1, max_length=36)
    plan_code: str = Field(default="", max_length=64)
    status: str = Field(default="trial", max_length=16)
    source: str = Field(default="manual", max_length=16)
    current_period_end: datetime | None = None
    notes: str = Field(default="", max_length=500)
    reason: str = Field(default="", max_length=500)


class AnnouncementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=120)
    body: str = Field(default="", max_length=2000)
    kind: str = Field(default="info", max_length=16)
    target: str = Field(default="all", max_length=64)
    status: str = Field(default="draft", max_length=16)


def _deny(db, *, admin, request, action, resource_type, resource_id, reason, detail):
    record_audit(db, action=action, resource_type=resource_type, resource_id=resource_id, actor=admin, request=request, status="denied", metadata={"reason": reason})
    db.commit()
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


@router.get("/superadmin/overview")
def superadmin_overview(
    days: int = Query(default=30, ge=1, le=365),
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    from app.services import admin_platform_service as platform
    return platform.get_overview(db, days)


# --- Plans ---
def _plan_dict(p: SubscriptionPlan) -> dict:
    return p.public()


@router.get("/superadmin/plans")
def list_plans(
    _admin=Depends(require_admin_permission(Permission.ADMIN_SUBSCRIPTION_READ)),
    db: Session = Depends(get_db),
):
    rows = db.execute(select(SubscriptionPlan).order_by(SubscriptionPlan.code)).scalars().all()
    return {"items": [_plan_dict(p) for p in rows], "billing_provider_configured": False}


@router.post("/superadmin/plans", status_code=status.HTTP_201_CREATED)
def create_plan(
    payload: PlanRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_SUBSCRIPTION_WRITE)),
    db: Session = Depends(get_db),
):
    code = payload.code.strip().lower().replace(" ", "-")
    name = payload.name.strip()
    if not code or not name:
        _deny(db, admin=admin, request=request, action="admin.subscription.plan_invalid", resource_type="subscription_plan", resource_id=None, reason="missing_code_or_name", detail="Plan code and name are required")
    if db.get(SubscriptionPlan, code) is not None or db.execute(select(SubscriptionPlan).where(SubscriptionPlan.code == code)).scalar_one_or_none():
        _deny(db, admin=admin, request=request, action="admin.subscription.plan_duplicate", resource_type="subscription_plan", resource_id=code, reason="duplicate_code", detail="Plan code already exists")
    period = payload.period.strip().lower()
    if period not in PERIODS:
        _deny(db, admin=admin, request=request, action="admin.subscription.plan_invalid", resource_type="subscription_plan", resource_id=code, reason="invalid_period", detail="Invalid period")
    plan = SubscriptionPlan(
        code=code, name=name[:80], price_xof=int(payload.price_xof),
        period=period, is_active=bool(payload.is_active),
        limits_json=json.dumps(_clean_limits(payload.limits), ensure_ascii=False),
        features_json=json.dumps([str(f)[:60] for f in (payload.features or []) if str(f).strip()][:30], ensure_ascii=False),
        description=(payload.description or "")[:1000],
        trial_days=int(payload.trial_days or 0),
        created_by_user_id=admin.id,
    )
    db.add(plan)
    db.flush()
    record_audit(db, action="admin.subscription.plan_created", resource_type="subscription_plan", resource_id=code, actor=admin, request=request, metadata={"code": code, "price_xof": plan.price_xof, "period": period})
    db.commit()
    db.refresh(plan)
    return _plan_dict(plan)


@router.patch("/superadmin/plans/{plan_code}")
def update_plan(
    plan_code: str,
    payload: PlanRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_SUBSCRIPTION_WRITE)),
    db: Session = Depends(get_db),
):
    code = plan_code.strip().lower()
    plan = db.execute(select(SubscriptionPlan).where(SubscriptionPlan.code == code)).scalar_one_or_none()
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found")
    # PATCH partiel reel : seuls les champs explicitement fournis sont modifies.
    # Cela evite d'ecraser prix/limites/description/actif avec les valeurs par defaut
    # de PlanRequest quand un admin ne veut changer qu'un seul champ.
    provided = payload.model_fields_set
    if not provided:
        return _plan_dict(plan)
    changes: dict[str, Any] = {}
    if "name" in provided:
        name = payload.name.strip()
        if not name:
            _deny(db, admin=admin, request=request, action="admin.subscription.plan_invalid", resource_type="subscription_plan", resource_id=code, reason="missing_name", detail="Plan name is required")
        plan.name = name[:80]; changes["name"] = plan.name
    if "price_xof" in provided:
        plan.price_xof = int(payload.price_xof); changes["price_xof"] = plan.price_xof
    if "period" in provided:
        period = payload.period.strip().lower()
        if period not in PERIODS:
            _deny(db, admin=admin, request=request, action="admin.subscription.plan_invalid", resource_type="subscription_plan", resource_id=code, reason="invalid_period", detail="Invalid period")
        plan.period = period; changes["period"] = period
    if "is_active" in provided:
        plan.is_active = bool(payload.is_active); changes["is_active"] = plan.is_active
    if "limits" in provided:
        plan.limits_json = json.dumps(_clean_limits(payload.limits), ensure_ascii=False)
        changes["limits"] = _clean_limits(payload.limits)
    if "features" in provided:
        plan.features_json = json.dumps([str(f)[:60] for f in (payload.features or []) if str(f).strip()][:30], ensure_ascii=False)
        changes["features"] = json.loads(plan.features_json)
    if "description" in provided:
        plan.description = (payload.description or "")[:1000]; changes["description"] = plan.description
    if "trial_days" in provided:
        plan.trial_days = int(payload.trial_days or 0); changes["trial_days"] = plan.trial_days
    plan.version = int(plan.version or 1) + 1
    record_audit(db, action="admin.subscription.plan_updated", resource_type="subscription_plan", resource_id=code, actor=admin, request=request, metadata={"changes": changes, "version": plan.version})
    db.commit()
    db.refresh(plan)
    return _plan_dict(plan)


# --- Abonnements entreprise ---
@router.get("/superadmin/subscriptions")
def list_subscriptions(
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = None,
    page: int = 1,
    page_size: int = 25,
    _admin=Depends(require_admin_permission(Permission.ADMIN_SUBSCRIPTION_READ)),
    db: Session = Depends(get_db),
):
    stmt = select(BusinessSubscription)
    if status_filter in STATUSES:
        stmt = stmt.where(BusinessSubscription.status == status_filter)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(BusinessSubscription.plan_code.ilike(pattern))
    stmt = stmt.order_by(BusinessSubscription.created_at.desc())
    rows, total = paginate(db, stmt, page, page_size)
    items = []
    for r in rows:
        d = r.public()
        biz = db.get(Business, r.business_id)
        d["business_name"] = biz.name if biz else None
        items.append(d)
    return {"items": items, "pagination": pagination_meta(page, page_size, total)}


@router.post("/superadmin/subscriptions", status_code=status.HTTP_201_CREATED)
def create_subscription(
    payload: SubscriptionRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_SUBSCRIPTION_WRITE)),
    db: Session = Depends(get_db),
):
    reason = (payload.reason or "").strip()
    if len(reason) < 3:
        _deny(db, admin=admin, request=request, action="admin.subscription.assigned_denied", resource_type="business_subscription", resource_id=payload.business_id, reason="missing_reason", detail="A reason is required to assign a subscription")
    if db.get(Business, payload.business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    plan_code = payload.plan_code.strip().lower()
    plan = db.execute(select(SubscriptionPlan).where(SubscriptionPlan.code == plan_code)).scalar_one_or_none() if plan_code else None
    if plan_code and plan is None:
        _deny(db, admin=admin, request=request, action="admin.subscription.assigned_denied", resource_type="business_subscription", resource_id=payload.business_id, reason="plan_not_found", detail="Subscription plan not found")
    status_val = payload.status.strip().lower()
    source_val = payload.source.strip().lower()
    if status_val not in STATUSES or source_val not in SOURCES:
        _deny(db, admin=admin, request=request, action="admin.subscription.assigned_denied", resource_type="business_subscription", resource_id=payload.business_id, reason="invalid_status_source", detail="Invalid status or source")
    # Unicité d'abonnement actif : une entreprise ne peut pas avoir deux
    # abonnements trial/active/past_due simultanés. Refus explicite et audité ;
    # l'index partiel unique (migration 0039) protège aussi en cas de course.
    if status_val in BusinessSubscription.ACTIVE_STATUSES:
        existing = db.execute(
            select(BusinessSubscription).where(
                BusinessSubscription.business_id == payload.business_id,
                BusinessSubscription.status.in_(BusinessSubscription.ACTIVE_STATUSES),
            )
        ).scalar_one_or_none()
        if existing is not None:
            record_audit(db, action="admin.subscription.assigned_denied", resource_type="business_subscription", resource_id=payload.business_id, actor=admin, request=request, status="denied", metadata={"reason": "active_subscription_exists", "existing_subscription_id": existing.id, "existing_status": existing.status})
            db.commit()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cette entreprise a déjà un abonnement actif (trial/active/past_due). Terminez-le ou passez-le en expired/cancelled/suspended avant d'en assigner un nouveau.")
    period_end = payload.current_period_end
    if period_end is None:
        days = 30
        if plan is not None:
            days = {"monthly": 30, "quarterly": 90, "yearly": 365, "one_time": 365}.get(plan.period, 30)
            if int(plan.trial_days or 0) > 0 and status_val == "trial":
                days = int(plan.trial_days)
        period_end = datetime.now(timezone.utc) + timedelta(days=max(1, days))
    snap = plan.public() if plan else {"code": plan_code, "name": plan_code}
    sub = BusinessSubscription(
        business_id=payload.business_id,
        plan_id=plan.id if plan else None,
        plan_code=plan_code,
        status=status_val,
        source=source_val,
        plan_snapshot_json=json.dumps(snap, ensure_ascii=False),
        current_period_end=period_end,
        amount_xof=int(plan.price_xof) if plan else 0,
        notes=payload.notes or "",
        assigned_by_user_id=admin.id,
    )
    db.add(sub)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        record_audit(db, action="admin.subscription.assigned_denied", resource_type="business_subscription", resource_id=payload.business_id, actor=admin, request=request, status="denied", metadata={"reason": "active_subscription_exists_race"})
        db.commit()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cette entreprise a déjà un abonnement actif (trial/active/past_due).")
    record_audit(db, action="admin.subscription.assigned", resource_type="business_subscription", resource_id=sub.id, business_id=payload.business_id, actor=admin, request=request, metadata={"plan_code": plan_code, "status": status_val, "source": source_val, "reason": reason, "amount_xof": sub.amount_xof})
    db.commit()
    db.refresh(sub)
    return sub.public()


# --- Annonces ---
@router.get("/superadmin/announcements")
def list_announcements(
    _admin=Depends(require_admin_permission(Permission.ADMIN_SUBSCRIPTION_READ)),
    db: Session = Depends(get_db),
):
    rows = db.execute(select(PlatformAnnouncement).order_by(PlatformAnnouncement.created_at.desc())).scalars().all()
    return {"items": [r.public() for r in rows], "note": "Aucun envoi externe (WhatsApp/email/SMS) n'est déclenché par la création d'une annonce."}


@router.post("/superadmin/announcements", status_code=status.HTTP_201_CREATED)
def create_announcement(
    payload: AnnouncementRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_CONTENT_WRITE)),
    db: Session = Depends(get_db),
):
    title = payload.title.strip()
    body = payload.body.strip()
    if not title or not body:
        _deny(db, admin=admin, request=request, action="admin.content.announcement_invalid", resource_type="announcement", resource_id=None, reason="missing_title_body", detail="Title and body are required")
    kind = payload.kind.strip().lower()
    if kind not in {"info", "warning", "maintenance", "success"}:
        kind = "info"
    ann_status = payload.status.strip().lower()
    if ann_status not in {"draft", "published", "archived"}:
        ann_status = "draft"
    ann = PlatformAnnouncement(
        title=title[:120], body=body[:2000], kind=kind,
        target=(payload.target or "all").strip()[:64],
        status=ann_status,
        created_by_user_id=admin.id,
        published_at=datetime.now(timezone.utc) if ann_status == "published" else None,
    )
    db.add(ann)
    db.flush()
    record_audit(db, action="admin.content.announcement_created", resource_type="announcement", resource_id=ann.id, actor=admin, request=request, metadata={"kind": kind, "status": ann_status, "target": ann.target})
    db.commit()
    db.refresh(ann)
    return ann.public()



# --- Détail entreprise (onglets) + révocation sessions marchand ---
@router.get("/superadmin/businesses/{business_id}")
def business_detail(
    business_id: str,
    _admin=Depends(require_admin_permission(Permission.ADMIN_BUSINESS_READ)),
    db: Session = Depends(get_db),
):
    from app.models.conversation import Conversation, Message
    from app.models.finance import Transaction
    from app.models.audit import AuditLog
    from app.services.admin_pii import mask_phone
    biz = db.get(Business, business_id)
    if biz is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    owner = db.get(User, biz.owner_user_id)
    tx_count = int(db.execute(select(func.count(Transaction.id)).where(Transaction.business_id == biz.id)).scalar_one() or 0)
    last_tx = db.execute(select(func.max(Transaction.occurred_at)).where(Transaction.business_id == biz.id)).scalar_one()
    conv_count = int(db.execute(select(func.count(Conversation.id)).where(Conversation.business_id == biz.id)).scalar_one() or 0)
    subs = db.execute(select(BusinessSubscription).where(BusinessSubscription.business_id == biz.id).order_by(BusinessSubscription.created_at.desc()).limit(5)).scalars().all()
    audits = db.execute(select(AuditLog).where(AuditLog.business_id == biz.id).order_by(AuditLog.created_at.desc()).limit(15)).scalars().all()
    return {
        "general": {"id": biz.id, "name": biz.name, "city": biz.city, "sector": getattr(biz, "sector", None), "timezone": biz.timezone, "currency": biz.currency, "created_at": biz.created_at.isoformat() if biz.created_at else None, "owner_id": biz.owner_user_id, "owner_name": owner.display_name if owner else None, "owner_email": owner.email if owner else None, "status": "active" if (owner and owner.is_active) else "suspended"},
        "users": [{"id": biz.owner_user_id, "display_name": owner.display_name if owner else None, "email": owner.email if owner else None, "phone_masked": mask_phone(owner.phone_number) if owner else None, "is_active": bool(owner.is_active) if owner else None, "created_at": owner.created_at.isoformat() if owner and owner.created_at else None} for _ in [0] if owner],
        "activity": {"transactions_count": tx_count, "conversations_count": conv_count, "last_transaction_at": last_tx.isoformat() if last_tx else None},
        "subscription": [s.public() for s in subs],
        "ai": {"note": "Consommation IA par entreprise: voir Supervision IA (merchant_id). Aucun montant inventé ici."},
        "whatsapp": {"conversations_count": conv_count},
        "security": {"owner_active": bool(owner.is_active) if owner else None},
        "history": [{"id": str(a.id), "action": a.action, "status": a.status, "actor_role": a.actor_role, "created_at": a.created_at.isoformat() if a.created_at else None} for a in audits],
        "note": "Aucune transaction financière ne peut être modifiée depuis cette console.",
    }


class RevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="", max_length=500)


@router.post("/superadmin/merchants/{user_id}/revoke-sessions")
def revoke_merchant_sessions(
    user_id: str,
    payload: RevokeRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_USER_WRITE)),
    db: Session = Depends(get_db),
):
    reason = (payload.reason or "").strip()
    if len(reason) < 3:
        _deny(db, admin=admin, request=request, action="admin.merchant.revoke_denied", resource_type="user", resource_id=user_id, reason="missing_reason", detail="A reason is required")
    user = db.get(User, user_id)
    if user is None or (user.role.value if hasattr(user.role, "value") else str(user.role)) != "merchant_owner":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Merchant not found")
    user.auth_token_version = int(user.auth_token_version or 0) + 1
    user.admin_token_version = int(getattr(user, "admin_token_version", 0) or 0) + 1
    record_audit(db, action="admin.merchant.sessions_revoked", resource_type="user", resource_id=user.id, actor=admin, request=request, metadata={"reason": reason, "auth_token_version": user.auth_token_version})
    db.commit()
    return {"user_id": user.id, "auth_token_version": user.auth_token_version, "revoked": True}


# --- Facturation honnête ---
@router.get("/superadmin/billing")
def billing_overview(
    _admin=Depends(require_admin_permission(Permission.ADMIN_BILLING_READ)),
    db: Session = Depends(get_db),
):
    active = int(db.execute(select(func.count(BusinessSubscription.id)).where(BusinessSubscription.status == "active")).scalar_one() or 0)
    trial = int(db.execute(select(func.count(BusinessSubscription.id)).where(BusinessSubscription.status == "trial")).scalar_one() or 0)
    expired = int(db.execute(select(func.count(BusinessSubscription.id)).where(BusinessSubscription.status == "expired")).scalar_one() or 0)
    past_due = int(db.execute(select(func.count(BusinessSubscription.id)).where(BusinessSubscription.status == "past_due")).scalar_one() or 0)
    manual_revenue = int(db.execute(select(func.coalesce(func.sum(BusinessSubscription.amount_xof), 0)).where(BusinessSubscription.status == "active")).scalar_one() or 0)
    return {
        "provider_configured": False,
        "status": "not_configured",
        "message": "Aucun prestataire de paiement n'est intégré au projet. Les montants ci-dessous sont les montants des plans assignés manuellement (source=manual/trial/comp), jamais des encaissements confirmés.",
        "counts": {"active": active, "trial": trial, "expired": expired, "past_due": past_due},
        "assigned_amount_xof_active": manual_revenue,
        "currency": "XOF",
        "payments": [],
        "note": "Aucun paiement n'est simulé comme réussi. Pour encaisser, brancher un prestataire réel (webhooks signés) puis journaliser chaque référence.",
    }


# --- Export CSV backend (agrégats, sans PII) ---
@router.get("/superadmin/exports/report.csv")
def export_report(
    request: Request,
    days: int = Query(default=30, ge=1, le=365),
    admin=Depends(require_admin_permission(Permission.ADMIN_REPORT_READ)),
    db: Session = Depends(get_db),
):
    from app.services import admin_platform_service as platform
    content, filename = platform.export_report_csv(db, days=days)
    if request is not None:
        record_audit(db, action="admin.exports.report_downloaded", resource_type="report", resource_id="overview_csv", actor=admin, request=request, metadata={"days": days})
        db.commit()
    return Response(content=content, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})
