"""Résolution déterministe des questions de suivi.

Ce module ne lit pas la base et n'écrit rien. Il transforme une question courte
(« Et hier ? », « Et mes dépenses ? ») en question complète à partir de la
question précédente. Les données financières restent calculées par le backend.
"""

from __future__ import annotations

import re

_METRIC_PATTERNS: dict[str, re.Pattern[str]] = {
    "sales": re.compile(r"\b(vente|ventes|vendu|chiffre d'affaires|chiffre d’affaires|revenue|sales)\b", re.I),
    "expenses": re.compile(r"\b(d[ée]pense|d[ée]penses|d[ée]caissement|expenses?)\b", re.I),
    "balance": re.compile(r"\b(solde|caisse|tr[ée]sorerie|mobile money|momo|balance|cash)\b", re.I),
    "credits": re.compile(r"\b(cr[ée]ance|cr[ée]ances|dette|dettes|impay[ée]|receivables?)\b", re.I),
    "stock": re.compile(r"\b(stock|stocks|rupture|r[ée]approvisionnement)\b", re.I),
}

_PERIOD_PATTERNS: dict[str, re.Pattern[str]] = {
    "yesterday": re.compile(r"\b(hier|yesterday)\b", re.I),
    "today": re.compile(r"\b(aujourd'hui|aujourd’hui|ce jour|today)\b", re.I),
    "last_week": re.compile(r"\b(semaine pass[ée]e|la semaine derni[èe]re|last week)\b", re.I),
    "last_month": re.compile(r"\b(mois dernier|le mois dernier|last month)\b", re.I),
    "week": re.compile(r"\b(semaine|hebdo|weekly|this week)\b", re.I),
    "month": re.compile(r"\b(mois|mensuel|monthly|this month)\b", re.I),
}

_METRIC_PHRASES = {
    "sales": "ai-je vendu",
    "expenses": "ai-je dépensé",
    "balance": "est mon solde",
    "credits": "clients me doivent",
    "stock": "produits sont à stock faible",
}

_METRIC_NOUNS = {
    "sales": "ventes",
    "expenses": "dépenses",
    "balance": "solde",
    "credits": "créances",
    "stock": "stock",
}

_PERIOD_PHRASES = {
    "yesterday": "hier",
    "today": "aujourd'hui",
    "last_week": "la semaine passée",
    "last_month": "le mois dernier",
    "week": "cette semaine",
    "month": "ce mois",
}

_FOLLOWUP_PERIOD_RE = re.compile(
    r"^\s*(?:et\s+)?(?:pour\s+)?(hier|aujourd'hui|aujourd’hui|aujourdhui|ce mois|cette semaine|"
    r"la semaine pass[ée]e|la semaine passee|le mois dernier)\s*\??\s*$",
    re.I,
)
_FOLLOWUP_METRIC_RE = re.compile(
    r"^\s*(?:et\s+)?(?:mes\s+|mon\s+|ma\s+)?"
    r"(ventes?|d[ée]penses?|solde|cr[ée]ances?|dettes?|stock)\s*\??\s*$",
    re.I,
)
_COMPARE_RE = re.compile(r"\bcompar\w*\b", re.I)
_DETAILS_RE = re.compile(r"\b(d[ée]tails|d[ée]tail|affiche|montre)\b", re.I)


def detect_metric(text: str | None) -> str | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    for metric, pattern in _METRIC_PATTERNS.items():
        if pattern.search(cleaned):
            return metric
    return None


def detect_period(text: str | None) -> str | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    # Les périodes les plus spécifiques d'abord.
    for period in ("yesterday", "last_week", "last_month", "today", "week", "month"):
        if _PERIOD_PATTERNS[period].search(cleaned):
            return period
    return None


def _metric_from_followup(token: str) -> str | None:
    lowered = token.lower()
    if lowered.startswith("vente"):
        return "sales"
    if lowered.startswith("dépense") or lowered.startswith("depense"):
        return "expenses"
    if lowered == "solde":
        return "balance"
    if lowered.startswith("créance") or lowered.startswith("creance") or lowered.startswith("dette"):
        return "credits"
    if lowered == "stock":
        return "stock"
    return None


def _period_from_followup(token: str) -> str | None:
    lowered = token.lower()
    if lowered == "hier":
        return "yesterday"
    if lowered in {"aujourd'hui", "aujourd’hui", "aujourdhui"}:
        return "today"
    if lowered == "ce mois":
        return "month"
    if lowered == "cette semaine":
        return "week"
    if lowered in {"la semaine passée", "la semaine passee"}:
        return "last_week"
    if lowered == "le mois dernier":
        return "last_month"
    return None


def _question_for(metric: str | None, period: str | None) -> str | None:
    if metric not in _METRIC_PHRASES:
        return None
    period_phrase = _PERIOD_PHRASES.get(period or "week", "cette semaine")
    if metric == "balance":
        return "Quel est mon solde ?"
    if metric == "credits":
        return "Quels clients me doivent encore de l'argent ?"
    if metric == "stock":
        return "Quels produits sont à stock faible ?"
    return f"Combien {_METRIC_PHRASES[metric]} {period_phrase} ?"


def expand_followup_query(text: str | None, previous_text: str | None) -> str:
    """Complète une question de suivi avec le contexte de la question précédente."""
    cleaned = (text or "").strip()
    previous = (previous_text or "").strip()
    if not cleaned or not previous:
        return cleaned

    previous_metric = detect_metric(previous)
    previous_period = detect_period(previous)

    period_match = _FOLLOWUP_PERIOD_RE.fullmatch(cleaned)
    if period_match:
        period = _period_from_followup(period_match.group(1)) or previous_period
        expanded = _question_for(previous_metric, period)
        return expanded or cleaned

    metric_match = _FOLLOWUP_METRIC_RE.fullmatch(cleaned)
    if metric_match:
        metric = _metric_from_followup(metric_match.group(1)) or previous_metric
        expanded = _question_for(metric, previous_period)
        return expanded or cleaned

    if _COMPARE_RE.search(cleaned):
        metric = detect_metric(cleaned) or previous_metric or "sales"
        current_period = previous_period or "week"
        target_period = detect_period(cleaned) or "last_month"
        metric_label = _METRIC_NOUNS.get(metric, "ventes")
        return (
            f"Compare les {metric_label} de {_PERIOD_PHRASES.get(current_period, 'cette semaine')} "
            f"avec {_PERIOD_PHRASES.get(target_period, 'le mois dernier')}."
        )

    if _DETAILS_RE.search(cleaned) and len(cleaned.split()) <= 5:
        metric = previous_metric or "sales"
        period = previous_period or "week"
        metric_label = _METRIC_NOUNS.get(metric, "ventes")
        return f"Affiche les détails des {metric_label} {_PERIOD_PHRASES.get(period, 'cette semaine')}."

    return cleaned
