"""Console Super Admin — extensions additifs (overview enrichi, recherche,
abonnements/offres, contenu, facturation honnête, exports, sécurité).

Chaque endpoint vérifie une permission backend (`require_admin_permission`);
les écritures exigent `ADMIN_SETTINGS_WRITE` (non délégable) et sont auditées.
Aucun secret, aucun paiement simulé, aucune donnée personnelle en export.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin_user, get_db, require_admin_permission
from app.core.rbac import Permission
from app.models.audit import AuditLog
from app.models.merchant import User
from app.services import admin_platform_service as platform
from app.services.admin_permission_service import effective_permissions
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin", tags=["admin-platform"])


class PlansRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plans: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


class AnnouncementsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


class RevokeSessionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="", max_length=500)


def _perms(db: Session, admin: User) -> set[str]:
    return {p.value for p in effective_permissions(db, admin.role)}


@router.get("/overview")
def get_overview(
    days: int = Query(default=30, ge=1, le=365),
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    return platform.get_overview(db, days)


@router.get("/search")
def global_search(
    q: str = Query(default="", max_length=120),
    admin=Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    # Recherche permission-aware: un admin ne voit que les collections autorisées.
    perms = _perms(db, admin)
    if not (perms & {"admin:user:read", "admin:business:read", "admin:transaction:read", "admin:audit:read", "admin:dashboard:read"}):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied")
    return platform.global_search(db, q=q, permissions=perms)


@router.get("/billing/status")
def billing_status(
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    plans = platform.get_subscription_plans(db)
    return {
        "provider_configured": False,
        "active_subscriptions": None,
        "expired_subscriptions": None,
        "subscription_revenue": None,
        "currency": "XOF",
        "status": "not_configured",
        "message": "Aucun prestataire de paiement détecté dans le projet (aucun modèle/moteur de facturation). Aucune transaction n'est simulée.",
        "plans": plans["plans"],
    }


@router.get("/subscriptions/plans")
def list_plans(
    _admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_READ)),
    db: Session = Depends(get_db),
):
    return platform.get_subscription_plans(db)


@router.put("/subscriptions/plans")
def save_plans(
    payload: PlansRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_WRITE)),
    db: Session = Depends(get_db),
):
    result = platform.save_subscription_plans(db, plans=payload.plans, actor_id=admin.id)
    record_audit(
        db,
        action="admin.subscriptions.plans_updated",
        resource_type="subscription_plan",
        resource_id=None,
        actor=admin,
        request=request,
        metadata={"plans_count": len(result["plans"]), "ids": [p.get("id") for p in result["plans"]]},
    )
    db.commit()
    return result


@router.get("/content/announcements")
def list_announcements(
    _admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_READ)),
    db: Session = Depends(get_db),
):
    return platform.get_announcements(db)


@router.put("/content/announcements")
def save_announcements(
    payload: AnnouncementsRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_WRITE)),
    db: Session = Depends(get_db),
):
    result = platform.save_announcements(db, items=payload.items, actor_id=admin.id)
    record_audit(
        db,
        action="admin.content.announcements_updated",
        resource_type="announcement",
        resource_id=None,
        actor=admin,
        request=request,
        metadata={"count": len(result["items"])},
    )
    db.commit()
    return result


@router.get("/security/summary")
def security_summary(
    _admin=Depends(require_admin_permission(Permission.ADMIN_AUDIT_READ)),
    db: Session = Depends(get_db),
):
    total_denied = int(db.execute(select(func.count(AuditLog.id)).where(AuditLog.status == "denied")).scalar_one() or 0)
    recent = db.execute(select(AuditLog).where(AuditLog.status.in_(["denied", "blocked", "failed", "error"])).order_by(AuditLog.created_at.desc()).limit(15)).scalars().all()
    admin_logins = db.execute(select(AuditLog).where(AuditLog.action.ilike("%login%")).order_by(AuditLog.created_at.desc()).limit(15)).scalars().all()
    return {
        "denied_total": total_denied,
        "recent_denied": [
            {"id": str(r.id), "action": r.action, "resource_type": r.resource_type, "status": r.status, "actor_role": r.actor_role, "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in recent
        ],
        "recent_admin_logins": [
            {"id": str(r.id), "action": r.action, "status": r.status, "actor_role": r.actor_role, "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in admin_logins
        ],
        "note": "Journal d'audit append-only (aucune suppression exposée). Les métadonnées sont déjà redactées à l'écriture.",
    }


@router.get("/exports/report.csv")
def export_report(
    days: int = Query(default=30, ge=1, le=365),
    request: Request = None,  # type: ignore[assignment]
    admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    content, filename = platform.export_report_csv(db, days=days)
    # Audit de l'export (agrégats uniquement, aucune PII).
    if request is not None:
        record_audit(
            db,
            action="admin.exports.report_downloaded",
            resource_type="report",
            resource_id="overview_csv",
            actor=admin,
            request=request,
            metadata={"days": days},
        )
        db.commit()
    return Response(content=content, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})
