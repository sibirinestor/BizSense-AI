"""Moteur de suggestions proactives WhatsApp — Mission 9.

Ce module est **en lecture seule** pour les données financières : il ne crée
ni vente, ni transaction, ni créance. Il réutilise les rapports backend
existants (`build_daily_report`, `answer_business_intelligence`,
`stock_service`, etc.) et ne produit que des suggestions justifiées.

Distinction impérative : `basis="fact"` (donnée enregistrée), `basis="estimate"`
(calcul backend explicite), `basis="hypothesis"` (piste à vérifier). Aucune
tendance n'est inventée ; une suggestion n'apparaît que si les chiffres
nécessaires existent.

Les notifications périodiques réutilisent l'infrastructure existante
`notification_service` / `notification_orchestrator`, avec consentement
WhatsApp explicite (`BusinessNotificationPreference.whatsapp_consent`) et
possibilité de désactiver. Le consentement n'est jamais implicite.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.intelligence import BusinessNotificationPreference
from app.models.merchant import Business
from app.services.business_intelligence_service import build_daily_report
from app.services.financial_calendar import business_now, business_today

# Seuil d'alerte « dépense inhabituelle » identique à
# business_intelligence_service.generate_alerts : pas de nouveau seuil inventé.
_UNUSUAL_EXPENSE_RATIO = 1.5
# Baisse de ventes significative vs même jour semaine précédente, comme
# business_intelligence_service.generate_alerts.
_SALES_DROP_RATIO = 0.7


@dataclass
class ProactiveSuggestion:
    kind: str
    title: str
    body: str
    category: str = "report"
    priority: str = "normal"
    basis: str = "fact"  # fact | estimate | hypothesis
    facts: dict[str, Any] = field(default_factory=dict)
    action_hint: str | None = None


@dataclass
class ProactiveReport:
    business_id: str
    currency: str
    report_date: date
    suggestions: list[ProactiveSuggestion] = field(default_factory=list)


def _money(amount, currency: str) -> str:
    return f"{int(amount):,}".replace(",", " ") + f" {currency}"


def _prefs_or_create(db: Session, business_id: str) -> BusinessNotificationPreference:
    prefs = (
        db.query(BusinessNotificationPreference)
        .filter(BusinessNotificationPreference.business_id == business_id)
        .first()
    )
    if prefs is None:
        prefs = BusinessNotificationPreference(
            business_id=business_id,
            enabled_categories_json="[]",
            channels_json='["in_app","voice"]',
            whatsapp_consent=False,
        )
        db.add(prefs)
        db.flush()
    return prefs


def get_whatsapp_proactive_consent(db: Session, business_id: str) -> bool:
    prefs = _prefs_or_create(db, business_id)
    return bool(getattr(prefs, "whatsapp_consent", False))


def set_whatsapp_proactive_consent(
    db: Session, business_id: str, enabled: bool, now: datetime | None = None
) -> bool:
    prefs = _prefs_or_create(db, business_id)
    prefs.whatsapp_consent = bool(enabled)
    prefs.whatsapp_consent_at = (now or datetime.now(timezone.utc)) if enabled else None
    if enabled:
        # Ajouter le canal WhatsApp sans écraser les préférences existantes.
        try:
            import json

            channels = json.loads(prefs.channels_json or '["in_app","voice"]')
            if not isinstance(channels, list):
                channels = ["in_app", "voice"]
        except Exception:
            channels = ["in_app", "voice"]
        if "whatsapp" not in channels:
            channels.append("whatsapp")
        prefs.channels_json = json.dumps(channels, ensure_ascii=False)
    db.flush()
    return prefs.whatsapp_consent


def collect_proactive_suggestions(
    db: Session, *, business_id: str, today: date | None = None, now: datetime | None = None
) -> ProactiveReport:
    business = db.get(Business, business_id)
    if business is None:
        return ProactiveReport(
            business_id=business_id, currency="XOF", report_date=today or date.today(), suggestions=[]
        )

    currency = (getattr(business, "currency", None) or "XOF").upper()
    report_date = today or business_today(business)
    now_dt = now or business_now(business)
    suggestions: list[ProactiveSuggestion] = []

    report = build_daily_report(db, business_id=business_id, report_date=report_date, now=now_dt)

    # 1. Stock faible : fait + seuil explicite.
    low_stock = list(report.stock.low_stock or [])
    if low_stock:
        names = ", ".join(
            f"{item.name} ({format_quantity(item.quantity)} {item.unit}"
            + (f"/{format_quantity(item.threshold)}" if item.threshold is not None else "")
            + ")"
            for item in low_stock[:5]
        )
        suggestions.append(
            ProactiveSuggestion(
                kind="low_stock",
                title="Stock faible",
                body=f"Produits à surveiller : {names}.",
                category="stock",
                priority="high" if any(item.quantity <= 0 for item in low_stock) else "normal",
                basis="fact",
                facts={"products": [item.model_dump(mode="json") for item in low_stock]},
                action_hint="Réapprovisionner ou vérifier les seuils.",
            )
        )

    # 2. Créance client en attente / en retard.
    receivables = report.receivables
    if receivables.outstanding > 0:
        body = (
            f"Créances en attente : {_money(receivables.outstanding, currency)}. "
            + (
                f"{receivables.overdue_count} en retard pour {_money(receivables.overdue_amount, currency)}."
                if receivables.overdue_count
                else "Aucune créance en retard aujourd'hui."
            )
        )
        suggestions.append(
            ProactiveSuggestion(
                kind="receivables",
                title="Créance client en attente",
                body=body,
                category="receivables",
                priority="high" if receivables.overdue_count else "normal",
                basis="fact",
                facts=receivables.model_dump(mode="json"),
                action_hint="Relancer le client ou enregistrer un remboursement après confirmation.",
            )
        )

    # 3. Baisse des encaissements / ventes vs même jour semaine précédente.
    sales = report.sales
    if (
        sales.same_weekday_revenue not in (None, 0)
        and sales.revenue < sales.same_weekday_revenue * _SALES_DROP_RATIO
    ):
        suggestions.append(
            ProactiveSuggestion(
                kind="sales_drop",
                title="Baisse des ventes",
                body=(
                    f"Ventes du jour ({_money(sales.revenue, currency)}) en baisse "
                    f"par rapport au même jour la semaine précédente "
                    f"({_money(sales.same_weekday_revenue, currency)})."
                ),
                category="sales",
                priority="high" if sales.revenue == 0 else "normal",
                basis="fact",
                facts={
                    "revenue": sales.revenue,
                    "same_weekday_revenue": sales.same_weekday_revenue,
                },
                action_hint="Vérifier la période, les ruptures et les crédits.",
            )
        )
    elif sales.previous_day_revenue not in (None, 0) and sales.change_vs_previous_day_pct is not None:
        suggestions.append(
            ProactiveSuggestion(
                kind="sales_trend",
                title="Progression/diminution des ventes",
                body=(
                    f"Ventes du jour : {_money(sales.revenue, currency)} ; "
                    f"hier : {_money(sales.previous_day_revenue, currency)} ; "
                    f"variation {sales.change_vs_previous_day_pct:+.1f}%."
                ),
                category="sales",
                basis="fact",
                facts={
                    "revenue": sales.revenue,
                    "previous_day_revenue": sales.previous_day_revenue,
                    "change_vs_previous_day_pct": sales.change_vs_previous_day_pct,
                },
            )
        )

    # 4. Dépenses inhabituelles vs hier. Fait + hypothèse explicite.
    expenses = report.expenses
    if expenses.previous_day_total not in (None, 0) and expenses.total > expenses.previous_day_total * _UNUSUAL_EXPENSE_RATIO:
        suggestions.append(
            ProactiveSuggestion(
                kind="unusual_expenses",
                title="Dépenses inhabituelles",
                body=(
                    f"Dépenses du jour ({_money(expenses.total, currency)}) supérieures à "
                    f"{_UNUSUAL_EXPENSE_RATIO}x celles d'hier ({_money(expenses.previous_day_total, currency)}). "
                    "Cause à vérifier ; aucune conclusion automatique."
                ),
                category="expenses",
                basis="hypothesis",
                facts={
                    "expenses": expenses.total,
                    "previous_day_total": expenses.previous_day_total,
                    "ratio_threshold": _UNUSUAL_EXPENSE_RATIO,
                },
                action_hint="Vérifier les dépenses du jour et les doublons.",
            )
        )

    # 5. Produits les plus vendus.
    top_products = list(report.stock.top_products or [])
    if top_products:
        top = top_products[0]
        suggestions.append(
            ProactiveSuggestion(
                kind="top_product",
                title="Produit le plus vendu",
                body=(
                    f"{top.description} : {format_quantity(top.quantity)} vendu(s), "
                    f"{_money(top.revenue, currency)}."
                ),
                category="sales",
                basis="fact",
                facts=top.model_dump(mode="json"),
            )
        )

    # 6. Incohérence trésorerie théorique vs montant déclaré.
    financial = report.financial
    if financial.cash_gap is not None and abs(financial.cash_gap) > 0:
        suggestions.append(
            ProactiveSuggestion(
                kind="cash_gap",
                title="Écart de caisse",
                body=f"Écart de caisse de {_money(financial.cash_gap, currency)} à expliquer.",
                category="cash",
                priority="high",
                basis="fact",
                facts={"cash_gap": financial.cash_gap},
                action_hint="Rapprocher le montant déclaré avec la trésorerie théorique.",
            )
        )

    # 7. Données manquantes.
    missing = list(report.data_quality.missing or [])
    if missing:
        suggestions.append(
            ProactiveSuggestion(
                kind="data_quality",
                title="Données manquantes",
                body="Données manquantes pour le bilan : " + ", ".join(missing) + ".",
                category="report",
                priority="low",
                basis="fact",
                facts={"missing": missing},
                action_hint="Compléter les informations pour des analyses plus sûres.",
            )
        )

    # 8. Résumé quotidien disponible.
    if report.text:
        suggestions.append(
            ProactiveSuggestion(
                kind="daily_summary",
                title="Résumé quotidien",
                body="Un résumé du jour est disponible : « bilan du jour ».",
                category="report",
                basis="fact",
                facts={"has_daily_report": True},
                action_hint="Écris « résumé du jour » ou « bilan du jour ».",
            )
        )

    return ProactiveReport(
        business_id=business_id,
        currency=currency,
        report_date=report_date,
        suggestions=suggestions,
    )


def format_quantity(value) -> str:
    try:
        from decimal import Decimal

        d = Decimal(str(value)).normalize()
        text = format(d, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text or "0"
    except Exception:
        return str(value)


def format_proactive_suggestions(report: ProactiveReport, *, business_name: str | None = None) -> str:
    if not report.suggestions:
        lines = ["📊 *Aucune suggestion proactive*", ""]
        if business_name:
            lines[0] = f"📊 *{business_name}*"
        lines.append(
            "Je n'ai pas assez de données enregistrées pour proposer une alerte. "
            "Je ne crée aucune tendance sans faits."
        )
        lines.append("")
        lines.append("Tu peux toujours demander : « comment se porte mon commerce ? », « qui me doit ? », « stock faible ».")
        return "\n".join(lines)

    title = "📊 *Suggestions BizSense AI*"
    if business_name:
        title = f"📊 *{business_name}*"
    lines = [title, "", "Faits calculés par le backend. Rien n'est inventé."]
    for s in report.suggestions:
        basis_label = {"fact": "fait", "estimate": "estimation", "hypothesis": "hypothèse"}.get(s.basis, s.basis)
        lines.append("")
        lines.append(f"• *{s.title}* [{basis_label}]")
        lines.append(s.body)
        if s.action_hint:
            lines.append(f"→ {s.action_hint}")
    lines.append("")
    lines.append("Ces suggestions sont des alertes, pas des écritures. Rien n'est enregistré sans confirmation.")
    return "\n".join(lines)


def answer_whatsapp_proactive(db: Session, *, business_id: str, locale: str = "fr") -> str:
    business = db.get(Business, business_id)
    report = collect_proactive_suggestions(db, business_id=business_id)
    return format_proactive_suggestions(report, business_name=getattr(business, "name", None))


def notify_whatsapp_proactive(
    db: Session, *, business_id: str, today: date | None = None
) -> list[str]:
    """Crée des notifications data-grounded, seulement avec consentement.

    Ne crée aucune écriture financière. Réutilise `create_notification` +
    `enqueue_deliveries`. Sans `whatsapp_consent`, aucun canal WhatsApp n'est
    activé ; `notification_orchestrator` ignore `whatsapp`.
    """

    if not get_whatsapp_proactive_consent(db, business_id):
        return []

    from app.services.notification_service import create_notification

    report = collect_proactive_suggestions(db, business_id=business_id, today=today)
    created: list[str] = []
    for s in report.suggestions:
        if s.kind == "daily_summary":
            continue
        notification = create_notification(
            db,
            business_id,
            category=s.category,
            priority=s.priority,
            title=s.title,
            body=s.body + (f"\n→ {s.action_hint}" if s.action_hint else ""),
            data={"kind": s.kind, "basis": s.basis, **s.facts},
            dedup_key=f"m9:{s.kind}:{report.report_date.isoformat()}",
            channels=["in_app", "whatsapp"],
        )
        if notification is not None:
            created.append(notification.id)
    return created
