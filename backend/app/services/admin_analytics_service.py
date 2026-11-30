"""Agrégations administratives réelles pour le centre de pilotage.

Aucune valeur n'est estimée : toutes les figures proviennent de requêtes SQL sur
les tables métier existantes. Les montants restent des entiers XOF.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.accounting import DailyAccountClose
from app.models.ai_analysis import AIFinancialAnalysis
from app.models.audit import AuditLog
from app.models.conversation import Message, WebhookEvent
from app.models.enums import TransactionStatus, UserRole
from app.models.finance import Transaction
from app.models.merchant import IdentityPhoneConflict, User


def _value(enum_or_str: Any) -> str:
    return enum_or_str.value if hasattr(enum_or_str, "value") else str(enum_or_str)


def _period_start(days: int) -> date:
    return datetime.now(timezone.utc).date() - timedelta(days=max(1, days) - 1)


def get_financial_activity(db: Session, days: int = 30) -> dict[str, Any]:
    start = _period_start(days)
    confirmed = Transaction.status == TransactionStatus.CONFIRMED

    rows = db.execute(
        select(Transaction.type, func.count(Transaction.id), func.coalesce(func.sum(Transaction.amount), 0))
        .where(confirmed, func.date(Transaction.occurred_at) >= start)
        .group_by(Transaction.type)
    ).all()

    by_type: dict[str, dict[str, int]] = {}
    for tx_type, count, total in rows:
        by_type[_value(tx_type)] = {"count": int(count), "amount": int(total or 0)}

    def line(key: str) -> dict[str, int]:
        entry = by_type.get(key, {"count": 0, "amount": 0})
        return {"count": entry["count"], "amount": entry["amount"]}

    status_rows = db.execute(
        select(Transaction.status, func.count(Transaction.id))
        .where(func.date(Transaction.occurred_at) >= start)
        .group_by(Transaction.status)
    ).all()
    by_status = {_value(status): int(count) for status, count in status_rows}

    daily_rows = db.execute(
        select(func.date(Transaction.occurred_at), Transaction.type, func.count(Transaction.id))
        .where(confirmed, func.date(Transaction.occurred_at) >= start)
        .group_by(func.date(Transaction.occurred_at), Transaction.type)
    ).all()
    daily: dict[str, dict[str, int]] = {}
    for day, tx_type, count in daily_rows:
        key = str(day)
        daily.setdefault(key, {})[_value(tx_type)] = int(count)

    closes = int(
        db.execute(
            select(func.count(DailyAccountClose.id)).where(
                func.date(DailyAccountClose.created_at) >= start
            )
        ).scalar_one()
        or 0
    )

    return {
        "period_days": days,
        "period_start": start.isoformat(),
        "counts": {
            "cash_sales": line("cash_sale")["count"],
            "mobile_money_sales": line("mobile_money_sale")["count"],
            "credit_sales": line("credit_sale")["count"],
            "repayments": line("customer_repayment")["count"],
            "expenses": line("expense")["count"],
            "stock_purchases": line("stock_purchase")["count"],
            "supplier_payments": line("supplier_payment")["count"],
            "personal_withdrawals": line("personal_withdrawal")["count"],
            "internal_transfers": line("internal_transfer")["count"],
            "owner_contributions": line("owner_contribution")["count"],
            "reconciliations": closes,
            "corrections": by_status.get("corrected", 0),
            "cancellations": by_status.get("cancelled", 0),
        },
        "amounts": {
            "cash_sales": line("cash_sale")["amount"],
            "mobile_money_sales": line("mobile_money_sale")["amount"],
            "collected_sales": line("cash_sale")["amount"] + line("mobile_money_sale")["amount"],
            "credit_sales": line("credit_sale")["amount"],
            "repayments": line("customer_repayment")["amount"],
            "expenses": line("expense")["amount"],
            "stock_purchases": line("stock_purchase")["amount"],
            "supplier_payments": line("supplier_payment")["amount"],
            "personal_withdrawals": line("personal_withdrawal")["amount"],
            "internal_transfers": line("internal_transfer")["amount"],
            "owner_contributions": line("owner_contribution")["amount"],
        },
        "by_type": by_type,
        "daily": [
            {"date": day, "types": daily[day]}
            for day in sorted(daily)
        ],
        "note": "Montants XOF entiers enregistrés par les commerçants. Aucun revenu BizSense AI.",
    }


def get_ai_analysis(db: Session, days: int = 30) -> dict[str, Any]:
    start = _period_start(days)
    status_rows = db.execute(
        select(AIFinancialAnalysis.status, func.count(AIFinancialAnalysis.id))
        .where(func.date(AIFinancialAnalysis.created_at) >= start)
        .group_by(AIFinancialAnalysis.status)
    ).all()
    provider_rows = db.execute(
        select(AIFinancialAnalysis.provider, func.count(AIFinancialAnalysis.id))
        .where(func.date(AIFinancialAnalysis.created_at) >= start)
        .group_by(AIFinancialAnalysis.provider)
    ).all()
    model_rows = db.execute(
        select(AIFinancialAnalysis.model, func.count(AIFinancialAnalysis.id))
        .where(func.date(AIFinancialAnalysis.created_at) >= start)
        .group_by(AIFinancialAnalysis.model)
    ).all()

    durations = db.execute(
        select(AIFinancialAnalysis.created_at, AIFinancialAnalysis.completed_at)
        .where(
            func.date(AIFinancialAnalysis.created_at) >= start,
            AIFinancialAnalysis.completed_at.is_not(None),
        )
        .limit(1000)
    ).all()
    seconds = [
        (completed - created).total_seconds()
        for created, completed in durations
        if completed >= created
    ]
    average = round(sum(seconds) / len(seconds), 2) if seconds else None

    return {
        "period_days": days,
        "period_start": start.isoformat(),
        "by_status": {_value(status): int(count) for status, count in status_rows},
        "by_provider": {_value(provider or "non renseigné"): int(count) for provider, count in provider_rows},
        "by_model": {_value(model or "non renseigné"): int(count) for model, count in model_rows},
        "average_duration_seconds": average,
        "sample_size": len(seconds),
        "cost_estimate": None,
        "observed_units": {
            "unit": "analysis",
            "analyses": int(sum(int(count) for _, count in status_rows)),
            "by_status": {_value(status): int(count) for status, count in status_rows},
            "by_provider": {_value(provider or "non renseigné"): int(count) for provider, count in provider_rows},
            "by_model": {_value(model or "non renseigné"): int(count) for model, count in model_rows},
            "latency_samples": len(seconds),
            "total_measured_seconds": round(sum(seconds), 2),
        },
        "note": "Unités réelles enregistrées ; aucun tarif ni usage fournisseur disponible, coût non calculable.",
    }


def get_language_stats(db: Session, days: int = 30) -> dict[str, Any]:
    start = _period_start(days)
    rows = db.execute(
        select(User.preferred_locale, func.count(User.id))
        .where(
            User.role == UserRole.MERCHANT_OWNER,
            func.date(User.created_at) >= start,
        )
        .group_by(User.preferred_locale)
    ).all()

    counts: dict[str, int] = {}
    for locale, count in rows:
        key = (locale or "non renseigné").strip().lower() or "non renseigné"
        counts[key] = counts.get(key, 0) + int(count)

    # Éwé et Mina sont deux langues distinctes : ne jamais les additionner.
    canonical = {
        "fr": counts.get("fr", 0) + counts.get("fr-fr", 0),
        "en": counts.get("en", 0) + counts.get("en-us", 0) + counts.get("en-gb", 0),
        "ewe": counts.get("ewe", 0),
        "mina": counts.get("mina", 0),
    }
    known = {"fr", "fr-fr", "en", "en-us", "en-gb", "ewe", "mina"}
    for key, value in counts.items():
        if key not in known:
            canonical[key] = value

    return {
        "period_days": days,
        "period_start": start.isoformat(),
        "source": "users.preferred_locale",
        "counts": canonical,
        "detected_from_messages": None,
        "note": "Langues déclarées par les commerçants. Aucune détection automatique fiable n’est enregistrée.",
    }


def get_incidents(db: Session, hours: int = 72) -> dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
    items: list[dict[str, Any]] = []

    webhook_errors = int(
        db.execute(
            select(func.count(WebhookEvent.id)).where(
                WebhookEvent.status.in_(["failed", "error"]),
                WebhookEvent.received_at >= cutoff,
            )
        ).scalar_one()
        or 0
    )
    if webhook_errors:
        items.append({
            "key": "whatsapp_webhook_errors",
            "category": "WhatsApp",
            "severity": "elevee",
            "count": webhook_errors,
            "status": "a_analyser",
            "source": "webhook_events",
            "description": "Événements webhook en échec ou en erreur.",
        })

    message_errors = int(
        db.execute(
            select(func.count(Message.id)).where(
                Message.status == "failed",
                Message.created_at >= cutoff,
            )
        ).scalar_one()
        or 0
    )
    if message_errors:
        items.append({
            "key": "whatsapp_message_errors",
            "category": "WhatsApp",
            "severity": "elevee",
            "count": message_errors,
            "status": "a_analyser",
            "source": "messages",
            "description": "Messages en échec de traitement.",
        })

    conflicts = int(
        db.execute(
            select(func.count(IdentityPhoneConflict.id)).where(
                IdentityPhoneConflict.status == "open"
            )
        ).scalar_one()
        or 0
    )
    if conflicts:
        items.append({
            "key": "identity_conflicts",
            "category": "Identité",
            "severity": "moyenne",
            "count": conflicts,
            "status": "ouvert",
            "source": "identity_phone_conflicts",
            "description": "Conflits d’identité téléphonique non résolus.",
        })

    audit_failures = int(
        db.execute(
            select(func.count(AuditLog.id)).where(
                AuditLog.status.in_(["denied", "blocked", "failed", "error"]),
                AuditLog.created_at >= cutoff,
            )
        ).scalar_one()
        or 0
    )
    if audit_failures:
        items.append({
            "key": "audit_failures",
            "category": "Sécurité",
            "severity": "moyenne",
            "count": audit_failures,
            "status": "a_analyser",
            "source": "audit_logs",
            "description": "Accès ou actions refusés par le backend.",
        })

    return {
        "window_hours": hours,
        "items": items,
        "note": "Signaux calculés à partir des tables techniques existantes. Aucun incident n’est inventé.",
    }
