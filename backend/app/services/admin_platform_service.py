"""Services admin additifs : overview enrichi, recherche, plans, contenu, exports.

Toutes les valeurs proviennent de tables existantes ou de PlatformSetting (config
non secrète). Aucune donnée fictive : quand une source n'existe pas (paiement,
abonnement prestataire), le service le signale explicitement.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.admin import PlatformSetting
from app.models.audit import AuditLog
from app.models.conversation import Conversation, Message, WebhookEvent
from app.models.enums import TransactionStatus, UserRole
from app.models.finance import Transaction
from app.models.merchant import Business, User, WhatsAppIdentity
from app.models.support import SupportTicket
from app.services.admin_analytics_service import get_incidents
from app.services.admin_supervision_service import get_dashboard

PLANS_KEY = "billing.plans"
ANNOUNCEMENTS_KEY = "content.announcements"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _period_bounds(days: int) -> tuple[date, date]:
    days = max(1, min(365, int(days or 30)))
    end = _now().date()
    start = end - timedelta(days=days - 1)
    return start, end


def _tx_sum(db: Session, start: date, end: date) -> int:
    return int(
        db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.status == TransactionStatus.CONFIRMED,
                func.date(Transaction.occurred_at) >= start,
                func.date(Transaction.occurred_at) <= end,
            )
        ).scalar_one()
        or 0
    )


def _tx_count(db: Session, start: date, end: date) -> int:
    return int(
        db.execute(
            select(func.count(Transaction.id)).where(
                func.date(Transaction.occurred_at) >= start,
                func.date(Transaction.occurred_at) <= end,
            )
        ).scalar_one()
        or 0
    )


def _new_merchants(db: Session, start: date, end: date) -> int:
    return int(
        db.execute(
            select(func.count(User.id)).where(
                User.role == UserRole.MERCHANT_OWNER,
                func.date(User.created_at) >= start,
                func.date(User.created_at) <= end,
            )
        ).scalar_one()
        or 0
    )


def _active_merchants(db: Session, start: date, end: date) -> int:
    # Activité = marchands ayant une transaction dans la période (signal réel).
    return int(
        db.execute(
            select(func.count(func.distinct(Business.owner_user_id)))
            .select_from(Transaction)
            .join(Business, Business.id == Transaction.business_id)
            .where(
                func.date(Transaction.occurred_at) >= start,
                func.date(Transaction.occurred_at) <= end,
            )
        ).scalar_one()
        or 0
    )


def _read_json_setting(db: Session, key: str, default: Any) -> Any:
    row = db.get(PlatformSetting, key)
    if row is None:
        return default
    try:
        return json.loads(row.value_json)
    except Exception:
        return default


def _write_json_setting(db: Session, *, key: str, value: Any, updated_by_user_id: str | None) -> PlatformSetting:
    row = db.get(PlatformSetting, key)
    payload = json.dumps(value, ensure_ascii=False, default=str)
    if row is None:
        row = PlatformSetting(key=key, value_json=payload, version=1, updated_by_user_id=updated_by_user_id)
        db.add(row)
    else:
        row.value_json = payload
        row.version = int(row.version or 0) + 1
        row.updated_by_user_id = updated_by_user_id
    db.flush()
    return row


def get_subscription_plans(db: Session) -> dict[str, Any]:
    plans = _read_json_setting(db, PLANS_KEY, [])
    if not isinstance(plans, list):
        plans = []
    normalized = []
    for p in plans:
        if not isinstance(p, dict):
            continue
        normalized.append(
            {
                "id": str(p.get("id") or ""),
                "name": str(p.get("name") or ""),
                "price_xof": int(p.get("price_xof") or 0),
                "period": str(p.get("period") or "monthly"),
                "active": bool(p.get("active", True)),
                "limits": p.get("limits") if isinstance(p.get("limits"), dict) else {},
                "features": p.get("features") if isinstance(p.get("features"), list) else [],
                "description": str(p.get("description") or ""),
            }
        )
    return {
        "plans": normalized,
        "billing_provider_configured": False,
        "note": "Aucun prestataire de paiement détecté dans le code. Les offres sont configurables, mais aucun encaissement réel n'est exécuté par cette console.",
    }


def save_subscription_plans(db: Session, *, plans: list[dict[str, Any]], actor_id: str | None) -> dict[str, Any]:
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in plans:
        plan_id = str(raw.get("id") or "").strip().lower().replace(" ", "-")[:48]
        name = str(raw.get("name") or "").strip()[:80]
        if not plan_id or not name or plan_id in seen:
            continue
        seen.add(plan_id)
        price = raw.get("price_xof", 0)
        price = int(price) if isinstance(price, (int, float)) and price >= 0 else 0
        period = str(raw.get("period") or "monthly").strip().lower()
        if period not in {"monthly", "quarterly", "yearly", "one_time"}:
            period = "monthly"
        limits = raw.get("limits") if isinstance(raw.get("limits"), dict) else {}
        safe_limits = {}
        for k in [
            "max_transactions", "max_ai_messages", "max_voice_messages",
            "max_users", "max_businesses", "max_storage_mb", "history_days",
        ]:
            v = limits.get(k)
            if v is None or v == "":
                safe_limits[k] = None
            elif isinstance(v, (int, float)) and v >= 0:
                safe_limits[k] = int(v)
        features = raw.get("features") if isinstance(raw.get("features"), list) else []
        cleaned.append(
            {
                "id": plan_id,
                "name": name,
                "price_xof": price,
                "period": period,
                "active": bool(raw.get("active", True)),
                "limits": safe_limits,
                "features": [str(f)[:60] for f in features if str(f).strip()][:30],
                "description": str(raw.get("description") or "")[:300],
            }
        )
    _write_json_setting(db, key=PLANS_KEY, value=cleaned, updated_by_user_id=actor_id)
    return get_subscription_plans(db)


def get_announcements(db: Session) -> dict[str, Any]:
    items = _read_json_setting(db, ANNOUNCEMENTS_KEY, [])
    if not isinstance(items, list):
        items = []
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "id": str(item.get("id") or ""),
                "title": str(item.get("title") or ""),
                "body": str(item.get("body") or ""),
                "kind": str(item.get("kind") or "info"),
                "target": str(item.get("target") or "all"),
                "status": str(item.get("status") or "draft"),
                "created_at": item.get("created_at"),
                "published_at": item.get("published_at"),
            }
        )
    out.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
    return {"items": out, "source": "legacy_json", "note": "Source legacy (PlatformSetting JSON) : dépréciée au profit des annonces SQL /superadmin/announcements ; bascule = décision humaine (Lot G). Aucun envoi WhatsApp/SMS/email externe n'est déclenché par cette API."}


def save_announcements(db: Session, *, items: list[dict[str, Any]], actor_id: str | None) -> dict[str, Any]:
    cleaned = []
    for raw in items[:100]:
        title = str(raw.get("title") or "").strip()[:120]
        body = str(raw.get("body") or "").strip()[:2000]
        if not title or not body:
            continue
        kind = str(raw.get("kind") or "info").strip().lower()
        if kind not in {"info", "warning", "maintenance", "success"}:
            kind = "info"
        target = str(raw.get("target") or "all").strip().lower()[:40]
        status = str(raw.get("status") or "draft").strip().lower()
        if status not in {"draft", "published", "archived"}:
            status = "draft"
        item_id = str(raw.get("id") or "").strip()[:64] or f"ann-{len(cleaned)+1}-{int(_now().timestamp())}"
        created_at = raw.get("created_at") or _iso(_now())
        published_at = raw.get("published_at")
        if status == "published" and not published_at:
            published_at = _iso(_now())
        if status != "published":
            published_at = None
        cleaned.append(
            {
                "id": item_id,
                "title": title,
                "body": body,
                "kind": kind,
                "target": target,
                "status": status,
                "created_at": created_at,
                "published_at": published_at,
            }
        )
    _write_json_setting(db, key=ANNOUNCEMENTS_KEY, value=cleaned, updated_by_user_id=actor_id)
    return get_announcements(db)


def get_overview(db: Session, days: int = 30) -> dict[str, Any]:
    start, end = _period_bounds(days)
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=(end - start).days)
    base = get_dashboard(db)

    total_merchants = int(base["totals"]["merchants"])
    active_merchants = int(base["totals"]["active_accounts"])
    suspended = int(base["totals"]["suspended_accounts"])
    businesses = int(base["totals"]["businesses"])
    tx_count = _tx_count(db, start, end)
    tx_volume = _tx_sum(db, start, end)
    prev_tx_count = _tx_count(db, prev_start, prev_end)
    prev_tx_volume = _tx_sum(db, prev_start, prev_end)
    new_merchants = _new_merchants(db, start, end)
    prev_new = _new_merchants(db, prev_start, prev_end)
    active_period = _active_merchants(db, start, end)
    prev_active = _active_merchants(db, prev_start, prev_end)

    # Activité récente (audit + inscriptions) — sans PII sensible.
    recent_audit = db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(8)).scalars().all()
    recent_users = db.execute(
        select(User).where(User.role == UserRole.MERCHANT_OWNER).order_by(User.created_at.desc()).limit(5)
    ).scalars().all()
    recent = []
    for log in recent_audit:
        recent.append(
            {
                "kind": "audit",
                "label": log.action,
                "status": log.status,
                "at": _iso(log.created_at),
                "resource_type": log.resource_type,
            }
        )
    for user in recent_users:
        recent.append(
            {
                "kind": "signup",
                "label": f"Nouvelle inscription: {user.display_name or user.email or user.id}",
                "status": "success",
                "at": _iso(user.created_at),
                "resource_type": "user",
            }
        )
    recent.sort(key=lambda x: str(x.get("at") or ""), reverse=True)

    # Alertes dérivées de signaux réels.
    incidents = get_incidents(db, hours=72).get("items", [])
    alerts = []
    for item in incidents:
        alerts.append(
            {
                "level": "critical" if item.get("severity") == "elevee" else "warning",
                "title": item.get("description"),
                "source": item.get("source"),
                "count": item.get("count"),
                "status": item.get("status"),
            }
        )
    # Budgets/quota IA non disponibles ici sans import lourd: l'UI IA les affiche.

    plans = get_subscription_plans(db)
    active_plans = [p for p in plans["plans"] if p.get("active")]

    return {
        "period_days": days,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "totals": {
            **base["totals"],
            "transactions_period": tx_count,
            "transaction_volume_period": tx_volume,
            "new_merchants_period": new_merchants,
            "active_merchants_period": active_period,
            "active_businesses_today": active_period if days == 1 else active_period,
            "subscription_plans_active": len(active_plans),
            "subscription_plans_total": len(plans["plans"]),
        },
        "comparisons": {
            "transactions_count": {"current": tx_count, "previous": prev_tx_count},
            "transaction_volume": {"current": tx_volume, "previous": prev_tx_volume},
            "new_merchants": {"current": new_merchants, "previous": prev_new},
            "active_merchants": {"current": active_period, "previous": prev_active},
        },
        "series": base["series"],
        "recent_activity": recent[:12],
        "alerts": alerts,
        "billing": {
            "provider_configured": False,
            "active_subscriptions": None,
            "expired_subscriptions": None,
            "subscription_revenue": None,
            "currency": "XOF",
            "status": "not_configured",
            "message": "Aucun prestataire de paiement/abonnement n'est connecté. Les revenus d'abonnement ne peuvent pas être calculés.",
        },
        "ai_costs": {
            "status": "see_ai_module",
            "message": "Les coûts IA réels/estimés sont disponibles dans Supervision IA (données mesurées).",
        },
        "whatsapp_costs": {
            "status": "not_configured",
            "message": "Aucun coût WhatsApp facturé n'est ingéré. Aucun montant inventé.",
        },
    }


def global_search(db: Session, *, q: str, permissions: set[str], limit: int = 6) -> dict[str, Any]:
    q = (q or "").strip()
    if len(q) < 2:
        return {"query": q, "results": []}
    pattern = f"%{q}%"
    results: list[dict[str, Any]] = []

    if "admin:user:read" in permissions:
        users = db.execute(
            select(User)
            .where(User.role == UserRole.MERCHANT_OWNER)
            .where(or_(User.email.ilike(pattern), User.display_name.ilike(pattern), User.id.ilike(pattern)))
            .order_by(User.created_at.desc())
            .limit(limit)
        ).scalars().all()
        for u in users:
            results.append({"kind": "merchant", "id": u.id, "label": u.display_name or u.email or u.id, "meta": u.email, "path": f"/merchants/{u.id}"})

    if "admin:business:read" in permissions:
        businesses = db.execute(
            select(Business).where(or_(Business.name.ilike(pattern), Business.city.ilike(pattern), Business.id.ilike(pattern))).order_by(Business.created_at.desc()).limit(limit)
        ).scalars().all()
        for b in businesses:
            results.append({"kind": "business", "id": b.id, "label": b.name, "meta": b.city, "path": f"/businesses?search={b.name}"})

    if "admin:transaction:read" in permissions:
        txs = db.execute(
            select(Transaction).where(or_(Transaction.id.ilike(pattern), Transaction.description.ilike(pattern), Transaction.category.ilike(pattern))).order_by(Transaction.occurred_at.desc()).limit(limit)
        ).scalars().all()
        for t in txs:
            results.append({"kind": "transaction", "id": t.id, "label": t.id, "meta": str(getattr(t.type, 'value', t.type)), "path": f"/transactions/{t.id}"})

    if "admin:user:read" in permissions:
        tickets = db.execute(
            select(SupportTicket).where(or_(SupportTicket.subject.ilike(pattern), SupportTicket.id.ilike(pattern))).order_by(SupportTicket.created_at.desc()).limit(limit)
        ).scalars().all()
        for t in tickets:
            results.append({"kind": "ticket", "id": t.id, "label": t.subject, "meta": t.status, "path": "/support"})

    if "admin:audit:read" in permissions:
        logs = db.execute(
            select(AuditLog).where(or_(AuditLog.action.ilike(pattern), AuditLog.resource_type.ilike(pattern), AuditLog.resource_id.ilike(pattern))).order_by(AuditLog.created_at.desc()).limit(limit)
        ).scalars().all()
        for log in logs:
            results.append({"kind": "audit", "id": log.id, "label": log.action, "meta": log.resource_type, "path": "/audit-logs"})

    return {"query": q, "results": results[: limit * 5]}


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralise l'injection de formules (OWASP CSV Injection) : toute cellule
    texte dont le premier caractère significatif est =, +, -, @, tab ou CR
    est préfixée d'une apostrophe, ce qui force Excel/LibreOffice à l'afficher
    comme du texte. Les nombres et booléens restent inchangés."""
    if isinstance(value, str):
        stripped = value.lstrip(" \t\r\n")
        if stripped[:1] in {"=", "+", "-", "@", "\t", "\r"}:
            return "'" + value
    return value


def export_report_csv(db: Session, *, days: int) -> tuple[str, str]:
    start, end = _period_bounds(days)
    overview = get_overview(db, days)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["section", "indicateur", "valeur", "periode_debut", "periode_fin"])
    totals = overview["totals"]
    for k, v in totals.items():
        writer.writerow(["overview", k, sanitize_csv_cell(v), start.isoformat(), end.isoformat()])
    for k, v in overview["comparisons"].items():
        writer.writerow(["comparison_current", k, sanitize_csv_cell(v.get("current")), start.isoformat(), end.isoformat()])
        writer.writerow(["comparison_previous", k, sanitize_csv_cell(v.get("previous")), start.isoformat(), end.isoformat()])
    writer.writerow(["billing", "provider_configured", False, start.isoformat(), end.isoformat()])
    writer.writerow(["billing", "subscription_revenue", "not_configured", start.isoformat(), end.isoformat()])
    return "\ufeff" + output.getvalue(), f"bizsense-superadmin-report-{days}d.csv"
