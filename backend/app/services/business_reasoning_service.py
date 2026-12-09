"""Moteur de diagnostic métier déterministe (Advisor 1.0).

Chaque diagnostic est une lecture argumentée de mouvements déjà confirmés :
observation, preuves chiffrées, période, causes possibles, confiance, limites
et action recommandée. Aucun bénéfice, aucune marge et aucune prévision ne sont
inventés. Les montants viennent exclusivement des services financiers backend
et toutes les lectures sont filtrées par ``business_id``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import TransactionStatus
from app.models.finance import CustomerReceivable, Transaction
from app.models.merchant import Business
from app.services import business_advisor as advisor
from app.services.business_intelligence_service import build_daily_report
from app.services.financial_calendar import business_today
from app.services.receivable_rules import (
    assess_receivable,
    is_open_receivable,
    receivable_remaining,
)
from app.services.weekly_summary_service import format_fcfa

DIAGNOSTIC_KINDS = (
    "cash_gap",
    "overdue_receivables",
    "receivables_accumulation",
    "expense_rise",
    "cash_drop",
    "activity_drop",
    "data_quality",
)

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "data_quality",
        re.compile(
            r"\bdonn[ée]es?\b.*\b(?:manqu\w*|incoh[ée]r\w*|qualit[ée]|fiab\w*|incompl[èe]t\w*)\b|"
            r"\binformations?\b.*\b(?:manqu\w*|incompl[èe]t\w*|incoh[ée]r\w*|fiab\w*)\b|"
            r"\b(?:manqu\w*|incompl[èe]t\w*|incoh[ée]r\w*)\b.*\b(?:donn[ée]es?|informations?)\b|"
            r"\bqualit[ée]\b.*\bdonn[ée]es?\b",
            re.I,
        ),
    ),
    (
        "cash_gap",
        re.compile(
            r"\b[ée]cart\s+de\s+caisse\b|\banomalie\b|\bincoh[ée]rence\s+(?:de\s+|dans\s+(?:la\s+)?)?(?:caisse|comptes?)\b|"
            r"\bsolde\s+n[ée]gatif\b|\bmanque\s+(?:de\s+)?caisse\b",
            re.I,
        ),
    ),
    (
        "overdue_receivables",
        re.compile(
            r"\b(?:cr[ée]ances?|clients?|dettes?)\b.*\b(?:retard|impay\w*|éch[ée]ance|echeance)\b|"
            r"\b(?:retard|impay[ée]s?|en\s+retard)\b.*\b(?:cr[ée]ances?|clients?|dettes?)\b",
            re.I,
        ),
    ),
    (
        "receivables_accumulation",
        re.compile(
            r"\bcr[ée]ances?\b.*\b(?:augment\w*|accumul\w*|montent|grimp\w*|explos\w*)\b|"
            r"\bclients?\b.*\bdoivent\b.*\b(?:plus|beaucoup|trop)\b|"
            r"\bimpay[ée]s?\b.*\b(?:augment\w*|accumul\w*|montent|grimp\w*|explos\w*)\b",
            re.I,
        ),
    ),
    (
        "expense_rise",
        re.compile(
            r"\bd[ée]penses?\b.*\b(?:augment\w*|hauss\w*|grimp\w*|explos\w*|montent)\b|"
            r"\bpourquoi\b.*\bd[ée]penses?\b",
            re.I,
        ),
    ),
    (
        "cash_drop",
        re.compile(
            r"\b(?:caisse|tr[ée]sorerie|argent)\b.*\b(?:baiss\w*|diminu\w*|chut\w*|manqu\w*)\b|"
            r"\bpourquoi\b.*\b(?:caisse|tr[ée]sorerie)\b",
            re.I,
        ),
    ),
    (
        "activity_drop",
        re.compile(
            r"\bventes?\b.*\b(?:baiss\w*|diminu\w*|chut\w*|ralenti\w*)\b|"
            r"\bactivit[ée]\b.*\b(?:baiss\w*|diminu\w*|chut\w*|ralenti\w*)\b",
            re.I,
        ),
    ),
)


@dataclass(frozen=True)
class BusinessDiagnostic:
    kind: str
    title: str
    observation: str
    evidence: list[str]
    period_start: date
    period_end: date
    possible_causes: list[str]
    confidence: str
    confidence_reason: str
    limits: list[str]
    action: str

    def as_message(self) -> str:
        lines = [
            f"🔎 *Diagnostic — {self.title}*",
            f"Période : {self.period_start.isoformat()} → {self.period_end.isoformat()}",
            "",
            f"Observation : {self.observation}",
            "",
            "Preuves :",
            *[f"• {item}" for item in self.evidence],
            "",
            "Causes possibles (à vérifier) :",
            *[f"• {item}" for item in self.possible_causes],
            "",
            f"Confiance : {self.confidence} — {self.confidence_reason}.",
            "Limites : " + "; ".join(self.limits) + ".",
            "",
            f"Action recommandée : {self.action}",
        ]
        return "\n".join(lines)


def detect_diagnostic_kind(text: str | None) -> str | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    for kind, pattern in _PATTERNS:
        if pattern.search(cleaned):
            return kind
    return None


def _period(business: Business, today: date) -> tuple[date, date, date, date, str, str]:
    return advisor.comparison_pair("week", today)


def _expense_total(activity) -> int:
    return activity.expenses + activity.stock + activity.supplier


def _confidence(
    *,
    current_transactions: int,
    previous_transactions: int,
    missing_data: bool,
) -> tuple[str, str]:
    if current_transactions == 0:
        return (
            "faible",
            "aucune opération confirmée sur la période, donc aucune tendance fiable",
        )
    if previous_transactions == 0:
        return (
            "moyenne",
            "la période de comparaison ne contient aucune opération",
        )
    if missing_data:
        return (
            "moyenne",
            "certaines données utiles manquent (catégories, coûts ou échéances)",
        )
    return (
        "élevée",
        "les deux périodes contiennent des opérations et les données clés sont présentes",
    )


def _open_receivable_rows(
    db: Session, business_id: str
) -> list[CustomerReceivable]:
    rows = list(
        db.execute(
            select(CustomerReceivable).where(
                CustomerReceivable.business_id == business_id
            )
        )
        .scalars()
        .all()
    )
    return [row for row in rows if is_open_receivable(row)]


def _overdue_rows(
    rows: list[CustomerReceivable], today: date
) -> list[CustomerReceivable]:
    start = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
    overdue: list[CustomerReceivable] = []
    for row in rows:
        if row.due_date is None:
            continue
        due = row.due_date
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        if due < start:
            overdue.append(row)
    return overdue


def build_diagnostic(
    db: Session,
    *,
    business_id: str,
    kind: str,
    today: date | None = None,
) -> BusinessDiagnostic | None:
    if kind not in DIAGNOSTIC_KINDS:
        return None
    business = db.get(Business, business_id)
    if business is None:
        return None
    today = today or business_today(business)
    current_start, current_end, previous_start, previous_end, label, previous_label = _period(
        business, today
    )
    current = advisor.period_activity(
        db, business_id=business_id, start=current_start, end=current_end
    )
    previous = advisor.period_activity(
        db, business_id=business_id, start=previous_start, end=previous_end
    )
    report = build_daily_report(db, business_id=business_id, report_date=today)
    missing_data = bool(report.data_quality.missing)
    confidence, confidence_reason = _confidence(
        current_transactions=current.transactions,
        previous_transactions=previous.transactions,
        missing_data=missing_data,
    )
    base_limits = [
        "uniquement les mouvements confirmés et enregistrés",
        "pas un bénéfice net : les charges fixes, impôts et coûts complets ne sont pas calculés",
        "les transferts entre comptes ne sont ni un revenu ni une dépense",
    ]

    if kind in {"cash_drop", "cash_gap"}:
        current_inflow, current_outflow, current_net = advisor.cash_movement(
            db, business_id=business_id, start=current_start, end=current_end
        )
        previous_inflow, previous_outflow, previous_net = advisor.cash_movement(
            db, business_id=business_id, start=previous_start, end=previous_end
        )
        negative = advisor.negative_balance_accounts(db, business_id=business_id)
        evidence = [
            f"Entrées caisse : {format_fcfa(current_inflow)} FCFA ; sorties : {format_fcfa(current_outflow)} FCFA.",
            f"Mouvement net de caisse : {format_fcfa(current_net)} FCFA.",
            f"Période précédente : net {format_fcfa(previous_net)} FCFA "
            f"(entrées {format_fcfa(previous_inflow)}, sorties {format_fcfa(previous_outflow)}).",
        ]
        if current_outflow:
            disbursement_categories = advisor.expense_breakdown(
                db,
                business_id=business_id,
                start=current_start,
                end=current_end,
                limit=3,
            )
            if disbursement_categories:
                details = ", ".join(
                    f"{category} ({format_fcfa(amount)} FCFA)"
                    for category, amount in disbursement_categories
                )
                evidence.append("Décaissements : " + details + ".")
        if negative:
            for alert in negative[:3]:
                evidence.append(
                    f"Argent attendu négatif sur {alert.account.name} : "
                    f"{format_fcfa(alert.theoretical_balance)} FCFA."
                )
        causes: list[str] = []
        if current_outflow > previous_outflow:
            causes.append(
                "Les sorties de caisse ont augmenté par rapport à la période précédente ; "
                "vérifie les achats de stock, paiements fournisseurs et dépenses exceptionnelles."
            )
        if current.credit_sales:
            causes.append(
                f"Des ventes à crédit ({format_fcfa(current.credit_sales)} FCFA) comptent dans "
                "l'activité mais n'ont pas encore rempli la caisse."
            )
        if current.withdrawals:
            causes.append(
                f"Des retraits personnels ({format_fcfa(current.withdrawals)} FCFA) sont sortis de la caisse."
            )
        if not causes:
            causes.append(
                "Aucune cause unique n'est démontrée par les chiffres ; compare les mouvements "
                "enregistrés avec ton comptage réel."
            )
        action = (
            "Relève les principales sorties de la période, vérifie les achats de stock et "
            "les dépenses exceptionnelles, puis rapproche la caisse de ton comptage réel."
        )
        return BusinessDiagnostic(
            kind=kind,
            title="Baisse ou tension de trésorerie",
            observation=(
                "La trésorerie nette de la semaine est négative."
                if current_net < 0
                else "La trésorerie progresse moins vite que la période précédente."
            ),
            evidence=evidence,
            period_start=current_start,
            period_end=current_end,
            possible_causes=causes,
            confidence=confidence,
            confidence_reason=confidence_reason,
            limits=base_limits + ["la caisse théorique n'est pas un comptage physique"],
            action=action,
        )

    if kind == "expense_rise":
        current_expenses = _expense_total(current)
        previous_expenses = _expense_total(previous)
        categories = advisor.expense_breakdown(
            db, business_id=business_id, start=current_start, end=current_end, limit=3
        )
        evidence = [
            f"Dépenses et achats : {format_fcfa(current_expenses)} FCFA cette semaine, "
            f"contre {format_fcfa(previous_expenses)} FCFA sur {previous_label}.",
            f"Dépenses d'exploitation : {format_fcfa(current.expenses)} FCFA ; "
            f"stock : {format_fcfa(current.stock)} FCFA ; fournisseurs : {format_fcfa(current.supplier)} FCFA.",
        ]
        for category, amount in categories:
            evidence.append(f"Poste {category} : {format_fcfa(amount)} FCFA.")
        causes = []
        if current.stock > previous.stock:
            causes.append(
                "Un achat de stock plus important peut expliquer la hausse ; il prépare peut-être "
                "des ventes futures, sans être une perte en soi."
            )
        if current.supplier > previous.supplier:
            causes.append(
                "Un paiement fournisseur plus important peut décaler la sortie d'argent sur cette période."
            )
        if current.expenses > previous.expenses:
            causes.append(
                "Une dépense d'exploitation ou une facture exceptionnelle peut expliquer l'écart ; "
                "vérifie les catégories ci-dessus."
            )
        if not causes:
            causes.append(
                "La hausse n'est pas expliquée par une catégorie unique ; vérifie les pièces et les dates."
            )
        return BusinessDiagnostic(
            kind=kind,
            title="Hausse des dépenses",
            observation=(
                "Les dépenses et achats augmentent par rapport à la période précédente "
                f"({label})."
            ),
            evidence=evidence,
            period_start=current_start,
            period_end=current_end,
            possible_causes=causes,
            confidence=confidence,
            confidence_reason=confidence_reason,
            limits=base_limits + ["les catégories non renseignées limitent l'explication"],
            action=(
                "Vérifie en priorité le premier poste de la liste, puis compare les dates et les "
                "pièces avec les achats réellement utiles au commerce."
            ),
        )

    if kind in {"receivables_accumulation", "overdue_receivables"}:
        rows = _open_receivable_rows(db, business_id)
        total = sum(receivable_remaining(row) for row in rows)
        overdue = _overdue_rows(rows, today)
        overdue_total = sum(receivable_remaining(row) for row in overdue)
        evidence = [
            f"Créances ouvertes : {len(rows)} client(s) pour {format_fcfa(total)} FCFA au total.",
            f"Créances échues : {len(overdue)} client(s) pour {format_fcfa(overdue_total)} FCFA.",
            f"Nouvelles ventes à crédit sur la période : {format_fcfa(current.credit_sales)} FCFA.",
            f"Remboursements reçus sur la période : {format_fcfa(current.repayments)} FCFA.",
        ]
        for row in sorted(overdue or rows, key=receivable_remaining, reverse=True)[:3]:
            name = row.customer_name or "Client"
            due = row.due_date.date().isoformat() if row.due_date else "sans échéance"
            evidence.append(
                f"{name} : {format_fcfa(receivable_remaining(row))} FCFA restants, échéance {due}."
            )
        causes = [
            "Un volume de ventes à crédit supérieur aux remboursements reçus fait mécaniquement monter l'encours.",
            "Une relance tardive ou une échéance non suivie peut expliquer la part échue.",
        ]
        if current.credit_sales == 0 and total > 0:
            causes.insert(
                0,
                "Aucune nouvelle vente à crédit sur la période : l'encours vient de crédits antérieurs.",
            )
        return BusinessDiagnostic(
            kind=kind,
            title=(
                "Créances en retard"
                if kind == "overdue_receivables"
                else "Accumulation des créances"
            ),
            observation=(
                f"{len(overdue)} créance(s) sont échues pour {format_fcfa(overdue_total)} FCFA."
                if kind == "overdue_receivables"
                else f"L'encours client atteint {format_fcfa(total)} FCFA."
            ),
            evidence=evidence,
            period_start=current_start,
            period_end=current_end,
            possible_causes=causes,
            confidence=confidence,
            confidence_reason=confidence_reason,
            limits=base_limits
            + ["le recouvrement réel dépend de la capacité et de la volonté de payer du client"],
            action=(
                "Relance d'abord les créances échues les plus élevées, sans modifier le montant dû, "
                "et note chaque remboursement reçu."
            ),
        )

    if kind == "activity_drop":
        evidence = [
            f"Ventes : {format_fcfa(current.sales)} FCFA cette semaine, "
            f"contre {format_fcfa(previous.sales)} FCFA sur {previous_label}.",
            f"Opérations confirmées : {current.transactions} cette semaine, "
            f"contre {previous.transactions} sur {previous_label}.",
            f"Encaissements : {format_fcfa(current.collected_sales)} FCFA ; "
            f"ventes à crédit : {format_fcfa(current.credit_sales)} FCFA.",
        ]
        causes = [
            "Une période plus courte, un jour férié ou une fermeture peuvent réduire l'activité.",
            "Des ventes non enregistrées ou enregistrées avec retard peuvent fausser la comparaison.",
            "Une baisse réelle de la demande reste possible ; les données ne permettent pas de la prouver seule.",
        ]
        return BusinessDiagnostic(
            kind=kind,
            title="Baisse d'activité",
            observation="Les ventes enregistrées diminuent par rapport à la période précédente.",
            evidence=evidence,
            period_start=current_start,
            period_end=current_end,
            possible_causes=causes,
            confidence=confidence,
            confidence_reason=confidence_reason,
            limits=base_limits + ["aucune prévision de ventes n'est calculée"],
            action=(
                "Vérifie d'abord que toutes les ventes de la période sont enregistrées, puis compare "
                "les produits vendus et les jours d'ouverture avant de conclure à une baisse durable."
            ),
        )

    if kind == "cash_gap":
        # Déjà traité avec cash_drop ci-dessus ; conservé pour la robustesse.
        return build_diagnostic(
            db, business_id=business_id, kind="cash_drop", today=today
        )

    # data_quality
    missing = list(report.data_quality.missing)
    evidence = []
    if missing:
        evidence.append("Données manquantes : " + ", ".join(missing) + ".")
    evidence.append(
        f"Opérations de la période : {current.transactions} ; "
        f"ventes à crédit : {format_fcfa(current.credit_sales)} FCFA."
    )
    evidence.append(
        f"Stock : {len(report.stock.low_stock)} produit(s) à surveiller ; "
        f"{report.stock.missing_cost_count} ligne(s) sans coût d'achat."
    )
    receivable_rows = list(
        db.execute(
            select(CustomerReceivable).where(
                CustomerReceivable.business_id == business_id
            )
        ).scalars().all()
    )
    inconsistent_receivables = [
        row for row in receivable_rows if assess_receivable(row).is_inconsistent
    ]
    if inconsistent_receivables:
        reason_counts: dict[str, int] = {}
        for row in inconsistent_receivables:
            reason = assess_receivable(row).reason
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        reason_summary = ", ".join(
            f"{count}× {reason}" for reason, count in sorted(reason_counts.items())
        )
        evidence.append(
            f"Créances incohérentes : {len(inconsistent_receivables)} ligne(s) "
            f"exclue(s) des encours ({reason_summary})."
        )
    possible_causes = [
        "Des opérations enregistrées sans catégorie, sans coût d'achat ou sans échéance limitent l'analyse.",
        "Une journée sans opération confirmée peut être une vraie fermeture ou un oubli d'enregistrement.",
    ]
    if inconsistent_receivables:
        possible_causes.append(
            "Certaines créances ont un statut et un reste dû incompatibles ; elles ne sont pas comptées comme encours valides."
        )
    return BusinessDiagnostic(
        kind=kind,
        title="Qualité des données",
        observation=(
            "Certaines informations utiles au diagnostic manquent ou sont incohérentes."
            if missing
            or inconsistent_receivables
            or report.stock.missing_cost_count
            else "Les données disponibles sont suffisantes pour les indicateurs de base."
        ),
        evidence=evidence,
        period_start=current_start,
        period_end=current_end,
        possible_causes=possible_causes,
        confidence=confidence,
        confidence_reason=confidence_reason,
        limits=base_limits,
        action=(
            "Renseigne les catégories, coûts d'achat et échéances des prochaines opérations ; "
            "corrige explicitement les statuts et restes dus incohérents ; "
            "ne complète jamais un chiffre manquant par une estimation."
        ),
    )
