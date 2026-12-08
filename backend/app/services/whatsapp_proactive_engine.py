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

import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.catalog import Product
from app.models.enums import TransactionType
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.intelligence import BusinessNotificationPreference
from app.models.merchant import Business
from app.models.sales import SaleLine
from app.services.business_intelligence_service import (
    build_daily_report,
    build_period_report,
)
from app.services.receivable_rules import is_open_receivable, receivable_remaining
from app.services.financial_calendar import (
    business_now,
    business_timezone,
    business_today,
    week_bounds,
)

logger = logging.getLogger(__name__)

# Seuil d'alerte « dépense inhabituelle » (proactif renforcé, aligné sur
# business_intelligence_service.generate_alerts) : +30 % vs hier.
_UNUSUAL_EXPENSE_RATIO = 1.3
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
        # Mêmes valeurs par défaut que le service de notifications : sinon un
        # commerce créé ici n'aurait aucune catégorie active et ne recevrait
        # jamais les relances « report ».
        from app.services.notification_service import DEFAULT_CATEGORIES, DEFAULT_CHANNELS

        prefs = BusinessNotificationPreference(
            business_id=business_id,
            enabled_categories_json=json.dumps(list(DEFAULT_CATEGORIES)),
            channels_json=json.dumps(list(DEFAULT_CHANNELS)),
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
                priority="high" if sales.change_vs_previous_day_pct <= -30 else "normal",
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


def post_confirmation_suggestion(
    db: Session, *, business_id: str, transactions: list[Transaction]
) -> str | None:
    """Une seule suggestion contextuelle après une confirmation réussie.

    Lecture seule, faits backend uniquement : reste dû du client concerné,
    stock faible sur un produit de la vente confirmée, ou dépense du jour
    inhabituelle. Aucune écriture, aucune invention ; ``None`` si rien
    de pertinent ne ressort de l’opération confirmée.
    """
    if not transactions:
        return None
    business = db.get(Business, business_id)
    currency = (getattr(business, "currency", None) or "XOF").upper()

    def _customer_open_total(customer_id) -> int:
        rows = db.execute(
            select(CustomerReceivable).where(
                CustomerReceivable.business_id == business_id,
                CustomerReceivable.customer_id == customer_id,
            )
        ).scalars().all()
        return sum(receivable_remaining(r) for r in rows if is_open_receivable(r))

    # 1) Contexte client : remboursement ou nouvelle vente à crédit.
    for tx in transactions:
        tx_type = TransactionType(tx.type) if not isinstance(tx.type, TransactionType) else tx.type
        if tx.customer_id and tx_type in (
            TransactionType.CUSTOMER_REPAYMENT,
            TransactionType.CREDIT_SALE,
        ):
            customer = db.get(Customer, tx.customer_id)
            name = customer.name if customer is not None else "Ce client"
            remaining = _customer_open_total(tx.customer_id)
            if tx_type == TransactionType.CUSTOMER_REPAYMENT:
                if remaining > 0:
                    return f"{name} a encore {_money(remaining, currency)} à te rembourser."
                return f"La dette de {name} est soldée ✅"
            return f"{name} te doit maintenant {_money(remaining, currency)} au total."

    # 2) Stock faible sur un produit de la vente confirmée.
    sale_ids = sorted({tx.sale_id for tx in transactions if tx.sale_id})
    if sale_ids:
        lines = db.execute(
            select(SaleLine).where(SaleLine.sale_id.in_(sale_ids))
        ).scalars().all()
        seen: set[str] = set()
        for line in lines:
            if not line.product_id or line.product_id in seen:
                continue
            seen.add(line.product_id)
            product = db.get(Product, line.product_id)
            if product is None or not product.track_stock:
                continue
            quantity = product.quantity
            if quantity <= 0 or (
                product.low_stock_threshold is not None
                and quantity <= product.low_stock_threshold
            ):
                return (
                    f"⚠️ Stock faible après cette vente : {product.name} "
                    f"({format_quantity(quantity)} {product.unit} restant)."
                )

    # 3) Dépense inhabituelle du jour (même seuil que les alertes).
    if any(
        (TransactionType(tx.type) if not isinstance(tx.type, TransactionType) else tx.type)
        == TransactionType.EXPENSE
        for tx in transactions
    ):
        report = collect_proactive_suggestions(db, business_id=business_id)
        for suggestion in report.suggestions:
            if suggestion.kind == "unusual_expenses":
                return suggestion.body
    return None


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
            "Pas assez d'opérations enregistrées pour te faire une alerte utile — "
            "je n'invente aucune tendance."
        )
        lines.append("")
        lines.append("Tu peux me demander : « comment se porte mon commerce ? », « qui me doit ? » ou « stock faible ».")
        return "\n".join(lines)

    title = "📊 *Suggestions BizSense AI*"
    if business_name:
        title = f"📊 *{business_name}*"
    lines = [title, "", "Que des chiffres vérifiés dans tes comptes."]
    for s in report.suggestions:
        basis_label = {"fact": "fait", "estimate": "estimation", "hypothesis": "hypothèse"}.get(s.basis, s.basis)
        lines.append("")
        lines.append(f"• *{s.title}* [{basis_label}]")
        lines.append(s.body)
        if s.action_hint:
            lines.append(f"→ {s.action_hint}")
    lines.append("")
    lines.append("Simple alerte, rien n'est enregistré sans ton accord.")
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


# --------------------------------------------------------------------------- #
# Relances planifiées : bilan du jour et bilan de la semaine
# --------------------------------------------------------------------------- #


def _fr_date(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def _daily_has_activity(report) -> bool:
    """Vrai dès qu'une écriture du jour existe : aucune relance à vide."""
    return bool(
        getattr(report.sales, "count", 0)
        or getattr(report.expenses, "count", 0)
        or getattr(report.collections, "repayments", 0)
        or getattr(report.receivables, "new_credit", 0)
        or getattr(report.receivables, "repayments_received", 0)
    )


def build_daily_recap(
    db: Session,
    *,
    business_id: str,
    report_date: date | None = None,
    now: datetime | None = None,
) -> tuple[str, bool]:
    """Texte de relance du soir + ``True`` si la journée contient des faits.

    Le corps reprend mot pour mot le bilan calculé par le backend : aucun
    montant n'est recalculé ni inventé ici.
    """
    report = build_daily_report(
        db, business_id=business_id, report_date=report_date, now=now
    )
    header = f"🔔 *Bilan du jour — {_fr_date(report.report_date)}*"
    if not _daily_has_activity(report):
        return (
            f"{header}\n\n"
            "Aujourd'hui : aucune vente, dépense ni remboursement enregistré. Rien n'est inventé.\n"
            "Si tu as fait des opérations sans me les dicter, écris-les-moi : je te préparerai un aperçu à valider.\n\n"
            "Tu peux aussi demander « quel est mon solde ? »."
        ), False
    lines = [header, "", report.text]
    solde = report.financial.theoretical_cash_total
    if solde is not None:
        lines.append(
            f"• Argent attendu sur tes comptes : {_money(solde, report.currency)} "
            "(calculé depuis tes opérations, pas un comptage réel)."
        )
    lines.append("")
    lines.append(
        "Réponds « détail du jour », « qui me doit ? » ou « conseils » pour aller plus loin."
    )
    return "\n".join(lines), True


def build_weekly_recap(
    db: Session,
    *,
    business_id: str,
    week_start: date | None = None,
    now: datetime | None = None,
) -> tuple[str, bool]:
    """Texte de relance hebdomadaire + ``True`` si la semaine contient des faits."""
    period = build_period_report(
        db, business_id, "weekly", period_start=week_start, now=now
    )
    facts = period.facts or {}
    # Le bilan hebdomadaire est agrégé sur les transactions confirmées : les
    # clés utiles sont ``activity`` (ventes/transactions) et ``expenses_total``.
    activity_facts = facts.get("activity") or {}
    revenue = int(
        activity_facts.get("sales_total")
        or facts.get("collected_sales_total")
        or 0
    )
    expenses = int(facts.get("expenses_total") or 0)
    transaction_count = int(activity_facts.get("transaction_count") or 0)
    activity = bool(revenue or expenses or transaction_count)
    header = (
        f"📅 *Bilan de la semaine — du {_fr_date(period.period_start)} "
        f"au {_fr_date(period.period_end)}*"
    )
    if not activity:
        return (
            f"{header}\n\n"
            "Aucune opération enregistrée cette semaine dans ton commerce.\n"
            "Enregistre tes ventes et dépenses : je préparerai le bilan suivant."
        ), False
    lines = [header, "", period.text]
    solde_semaine = facts.get("expected_cash_total")
    if solde_semaine is not None:
        lines.append(
            f"• Argent attendu sur tes comptes : "
            f"{_money(solde_semaine, period.currency)} (calculé depuis tes opérations enregistrées)."
        )
    lines.append("")
    lines.append(
        "Demande-moi « compare avec la semaine dernière » ou "
        "« quels produits marchent le mieux ? » pour approfondir."
    )
    return "\n".join(lines), True


def _recap_exists(db: Session, business_id: str, dedup_key: str) -> bool:
    """Vérification bon marché avant de recalculer un bilan complet."""
    from app.models.intelligence import BusinessNotification

    return (
        db.query(BusinessNotification)
        .filter(
            BusinessNotification.business_id == business_id,
            BusinessNotification.dedup_key == dedup_key,
        )
        .first()
        is not None
    )


# Un balayage par heure et par processus : les relances sont idempotentes en
# base, mais recalculer un bilan complet à chaque tour du worker serait inutile.
_LAST_SWEEP: dict[str, datetime] = {}


def _sweep_due(cfg: Settings) -> bool:
    interval = max(60, int(getattr(cfg, "whatsapp_recap_sweep_seconds", 3600)))
    last = _LAST_SWEEP.get("at")
    current = datetime.now(timezone.utc)
    if last is not None and (current - last).total_seconds() < interval:
        return False
    _LAST_SWEEP["at"] = current
    return True


def reset_recap_sweep_state() -> None:
    """Réinitialise le garde-fou mémoire (tests, redémarrage explicite)."""
    _LAST_SWEEP.clear()


def _business_local_now(
    business: Business, now: datetime | None
) -> datetime:
    if now is None:
        return business_now(business)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc).astimezone(business_timezone(business))
    return now.astimezone(business_timezone(business))


def generate_scheduled_recaps(
    db: Session,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
    business_ids: list[str] | None = None,
    force: bool = False,
) -> list[str]:
    """Crée au plus une relance « bilan du jour » et une « bilan de semaine ».

    Règles :
    - consentement WhatsApp explicite obligatoire, sinon rien n'est créé ;
    - une seule notification par jour et par semaine et par commerce, garantie
      par ``dedup_key`` ;
    - bilan du jour envoyé même sans activité pour les commerçants consentants
      (texte honnête « aucune opération ») ; bilan de semaine seulement si la
      semaine contient des faits ;
    - aucune écriture financière : uniquement une notification à partir des
      rapports backend.
    """
    cfg = settings or get_settings()
    if not cfg.whatsapp_recap_enabled:
        return []
    if not force and not _sweep_due(cfg):
        return []

    from app.services.notification_service import create_notification

    query = db.query(BusinessNotificationPreference).filter(
        BusinessNotificationPreference.whatsapp_consent.is_(True)
    )
    if business_ids is not None:
        if not business_ids:
            return []
        query = query.filter(
            BusinessNotificationPreference.business_id.in_(business_ids)
        )
    limit = max(1, int(cfg.whatsapp_recap_max_businesses))
    prefs_rows = query.limit(limit).all()

    created: list[str] = []
    for prefs in prefs_rows:
        business = db.get(Business, prefs.business_id)
        if business is None:
            continue
        local_now = _business_local_now(business, now)
        if local_now.hour < int(cfg.whatsapp_recap_hour):
            continue

        day = local_now.date()
        daily_dedup_key = f"recap:daily:{business.id}:{day.isoformat()}"
        daily_text: str | None = None
        daily_activity = False
        if not _recap_exists(db, business.id, daily_dedup_key):
            try:
                daily_text, daily_activity = build_daily_recap(
                    db, business_id=business.id, report_date=day, now=local_now
                )
            except Exception:  # noqa: BLE001 - une relance ne casse jamais le worker
                logger.exception("recap_daily_failed business_id=%s", business.id)
        if daily_text is not None:
            notification = create_notification(
                db,
                business.id,
                category="report",
                priority="normal",
                title=f"Bilan du jour — {_fr_date(day)}",
                body=daily_text,
                data={"kind": "daily_recap", "basis": "fact", "date": day.isoformat()},
                dedup_key=daily_dedup_key,
                channels=["in_app", "whatsapp"],
                now=local_now,
            )
            if notification is not None:
                created.append(notification.id)

        if (
            cfg.whatsapp_recap_weekly_enabled
            and local_now.weekday() == int(cfg.whatsapp_recap_weekly_weekday)
        ):
            week_start, week_end = week_bounds(day, business)
            weekly_dedup_key = f"recap:weekly:{business.id}:{week_start.isoformat()}"
            weekly_text: str | None = None
            weekly_activity = False
            if not _recap_exists(db, business.id, weekly_dedup_key):
                try:
                    weekly_text, weekly_activity = build_weekly_recap(
                        db, business_id=business.id, week_start=week_start, now=local_now
                    )
                except Exception:  # noqa: BLE001
                    logger.exception("recap_weekly_failed business_id=%s", business.id)
            if weekly_text is not None:
                if weekly_activity:
                    notification = create_notification(
                        db,
                        business.id,
                        category="report",
                        priority="normal",
                        title=(
                            f"Bilan de la semaine — {_fr_date(week_start)} "
                            f"au {_fr_date(week_end)}"
                        ),
                        body=weekly_text,
                        data={
                            "kind": "weekly_recap",
                            "basis": "fact",
                            "week_start": week_start.isoformat(),
                        },
                        dedup_key=weekly_dedup_key,
                        channels=["in_app", "whatsapp"],
                        now=local_now,
                    )
                    if notification is not None:
                        created.append(notification.id)
    return created
