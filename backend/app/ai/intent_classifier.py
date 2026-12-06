"""Classification déterministe des intentions de l'assistant Web.

Aucun appel IA, aucun coût. Le module sert à qualifier un message avant de
choisir un parcours : opération, consultation, analyse, conseil ou ambiguïté.
Il ne remplace jamais l'extraction financière ni les confirmations backend.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum


class AssistantIntent(str, Enum):
    RECORD_SALE = "record_sale"
    RECORD_EXPENSE = "record_expense"
    QUERY_SALES = "query_sales"
    QUERY_EXPENSES = "query_expenses"
    QUERY_BALANCE = "query_balance"
    QUERY_MOBILE_MONEY = "query_mobile_money"
    MANAGE_CREDITS = "manage_credits"
    RECORD_REPAYMENT = "record_repayment"
    QUERY_STOCK = "query_stock"
    ANALYZE_PERFORMANCE = "analyze_performance"
    COMPARE_PERIODS = "compare_periods"
    ASK_ADVICE = "ask_advice"
    ASK_EXPLANATION = "ask_explanation"
    GREETING = "greeting"
    REQUEST_SITE_LINK = "request_site_link"
    # Common aliases kept for compatibility with callers/tests.
    REQUEST_LINK = REQUEST_SITE_LINK
    ASK_LINK = REQUEST_SITE_LINK
    SITE_LINK = REQUEST_SITE_LINK
    LINK_REQUEST = REQUEST_SITE_LINK
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class IntentResult:
    intent: AssistantIntent
    confidence: float
    reason: str


_AMOUNT_RE = re.compile(
    r"(?<!\d)(?:\d{1,3}(?:[ \u00A0.,]\d{3})+|\d+)(?:\s*(?:fcfa|f\s*cfa|cfa|francs?|xof|f))?(?!\d)",
    re.IGNORECASE,
)
_QUESTION_RE = re.compile(
    r"^\s*(combien|quel|quelle|quels|quelles|comment|pourquoi|est-ce|"
    r"peux-tu|tu peux|donne|montre|affiche|explique|compare|"
    r"how|what|which|show|tell|give)\b",
    re.IGNORECASE,
)
_GREETING_RE = re.compile(
    r"^\s*(bonjour|salut|bonsoir|hello|coucou|merci|ok|d'accord|"
    r"comment (?:ça|ca) va)[\s!.,?]*$",
    re.IGNORECASE,
)
_SITE_LINK_RE = re.compile(
    r"\blien\b.*\bsite\b|\bsite\b.*\blien\b|\blien\b.*\bbizsense\b",
    re.IGNORECASE,
)

_COMPARE_RE = re.compile(r"\bcompar\w*\b|\bversus\b|\bvs\b", re.IGNORECASE)
_REPAYMENT_RE = re.compile(
    r"\b(rembours\w*|a paye sa dette|a payé sa dette|a regle sa dette|a réglé sa dette)\b",
    re.IGNORECASE,
)
_CREDIT_RE = re.compile(
    r"\b(crédits?|credits?|dette|dettes|doit|doivent|impayés?|impayes?|crédences?|creances?|créances?|"
    r"créance|creance|impaye|impayes)\b",
    re.IGNORECASE,
)
_STOCK_RE = re.compile(
    r"\b(stock|stocks|rupture|réapprovisionnement|reapprovisionnement|réapprovisionner|reapprovisionner|"
    r"reste|restant|restants|inventaire|quantite|quantité)\b",
    re.IGNORECASE,
)
_MOBILE_RE = re.compile(r"\b(mobile money|momo|tmoney|t-money|flooz|wave|orange money)\b", re.IGNORECASE)
_BALANCE_RE = re.compile(r"\b(solde|caisse|trésorerie|tresorerie|balance|argent|cash|liquidités|liquidites|fonds|disponible)\b", re.IGNORECASE)
_SALES_RE = re.compile(
    r"\b(vente|ventes|vendu|vends|vendre|chiffre d'affaires|chiffre d’affaires|chiffre|encaiss\w*|encaissement|encaissements|"
    r"revenue|sales|recette|recettes|revenu|revenus|entree|entrees|entrée|entrées|gain|gains)\b",
    re.IGNORECASE,
)
_EXPENSES_RE = re.compile(
    r"\b(dépens\w*|depens\w*|décaissement\w*|decaissement\w*|payé|paye|payer|acheté|achete|achats?|facture|argent|expenses?|"
    r"sortie|sorties|cout|coût|frais)\b",
    re.IGNORECASE,
)
_SALE_ACTION_RE = re.compile(r"\b(vendu|vends|vendre|vente|note|ajoute|encaisse|encaissé|chiffre)\b", re.IGNORECASE)
_EXPENSE_ACTION_RE = re.compile(
    r"\b(payé|paye|payer|acheté|achete|achat|achats|dépense|depense|frais|facture)\b",
    re.IGNORECASE,
)
_ANALYSIS_RE = re.compile(
    r"\b(analyse|performance|tendance|évolution|evolution|comment va|comment se porte|"
    r"santé|sante|difficult\w*|difficulte\w*|risque|surveiller|produits?|vend\w*|se porte|"
    r"rentable|rentabilité|rentabilite|pourquoi|baisse|hausse|diminu\w*|augment\w*|évolution|evolution|tendance|marge|bénéfice|benefice|profit)\b",
    re.IGNORECASE,
)
_PRODUCT_SALE_HINT_RE = re.compile(
    r"\b\d+\s+[a-zà-ÿ][a-zà-ÿ'\-]*\s+(?:à|a)\s+\d",
    re.IGNORECASE,
)
_ADVICE_RE = re.compile(
    r"\b(conseil\w*|recommand\w*|que devrais|que dois|comment améliorer|comment ameliorer|"
    r"que faire|quoi faire|aide-moi|aide|améliorer|ameliorer|optimiser|stratégie|strategie|"
    r"mieux gérer|gerer mon argent|gérer mon commerce)\b",
    re.IGNORECASE,
)
_EXPLANATION_RE = re.compile(r"\b(pourquoi|explique|expliquer|raison|cause|d'ou|d’ou|dou)\b", re.IGNORECASE)
_CA_RE = re.compile(
    r"^(?:mon |le |la )?ca\s*\??$|\b(?:mon|le|la) ca\b", re.IGNORECASE
)
_EARNINGS_RE = re.compile(r"\b(gagne|gagner|gagnes|recettes?)\b", re.IGNORECASE)
_QUERY_VERB_RE = re.compile(
    r"\b(connaitre|savoir|voir|montre|montrer|affiche|afficher|donne|donner|combien|quel|quelle|quels|quelles)\b",
    re.IGNORECASE,
)
_SUMMARY_RE = re.compile(
    r"\b(voir|afficher|montrer|donne|fais|fais-moi|resume|résume)\b.*\b(chiffres?|situation|resume|bilan|point|rapport|aperçu|apercu|synthèse|synthese)\b|"
    r"\b(bilan|résumé|resume|situation|point|rapport|synthèse|synthese)\b|\bmes chiffres\b",
    re.IGNORECASE,
)


def _normalize_for_intent(text: str) -> str:
    """Normalise prudemment sans réécrire le sens d'une demande.

    Seules quelques fautes fréquentes et documentées sont corrigées. Les
    montants et les verbes d'action restent inchangés ; une demande ambiguë ne
    devient jamais une opération financière.
    """
    value = (text or "").lower().replace("’", "'")
    value = unicodedata.normalize("NFKD", value)
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = re.sub(r"\s+", " ", value).strip()
    conservative_fixes = (
        (r"\bjai\b", "j'ai"),
        (r"\bje veut\b", "je veux"),
        (r"\bvandu\b", "vendu"),
        (r"\bconnetre\b", "connaitre"),
        (r"\bfric\b", "argent"),
        (r"\bthune\b", "argent"),
        (r"\bbusiness\b", "commerce"),
        (r"\brecettes?\b", "ventes"),
        (r"\brevenus?\b", "ventes"),
        (r"\bgains?\b", "ventes"),
        (r"\bentrees?\b", "ventes"),
        (r"\bsorties?\b", "depenses"),
        (r"\bcaise\b", "caisse"),
        (r"\bbenef(?:ice)?\b", "benefice"),
        (r"\bprofit\b", "benefice"),
    )
    for pattern, replacement in conservative_fixes:
        value = re.sub(pattern, replacement, value, flags=re.IGNORECASE)
    # Supprime les formules de politesse qui n'apportent pas de sens.
    value = re.sub(
        r"\b(s'il te plait|s'il vous plait|stp|svp|please|merci(?: beaucoup| bien)?|tu peux|peux[- ]tu|peux tu|dis[- ]moi|dis moi|montre[- ]moi|montre moi|donne[- ]moi|donne moi)\b",
        " ",
        value,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", value).strip()


def has_amount(text: str) -> bool:
    return bool(_AMOUNT_RE.search(text or ""))


def is_question(text: str) -> bool:
    cleaned = (text or "").strip()
    if "?" in cleaned or _QUESTION_RE.search(cleaned):
        return True
    # Une question naturelle peut ne pas commencer par le mot interrogatif.
    return bool(
        re.search(
            r"\b(combien|quel|quelle|quels|quelles|comment|pourquoi)\b",
            cleaned,
            re.IGNORECASE,
        )
    )


def classify_intent(text: str | None) -> IntentResult:
    cleaned = (text or "").strip()
    if not cleaned:
        return IntentResult(AssistantIntent.AMBIGUOUS, 0.0, "empty")

    normalized = _normalize_for_intent(cleaned)
    if _GREETING_RE.fullmatch(normalized):
        return IntentResult(AssistantIntent.GREETING, 0.99, "greeting_only")
    if len(cleaned) <= 40 and not has_amount(normalized) and re.match(
        r"^(bonjour|salut|bonsoir|hello|coucou|merci)\b", normalized
    ):
        return IntentResult(AssistantIntent.GREETING, 0.9, "greeting_short")

    if _SITE_LINK_RE.search(normalized):
        return IntentResult(AssistantIntent.REQUEST_SITE_LINK, 0.95, "site_link_request")

    if _COMPARE_RE.search(normalized):
        return IntentResult(AssistantIntent.COMPARE_PERIODS, 0.95, "comparison")

    if _REPAYMENT_RE.search(normalized) and (has_amount(normalized) or _SALE_ACTION_RE.search(normalized)):
        return IntentResult(AssistantIntent.RECORD_REPAYMENT, 0.9, "repayment_action")

    if (
        has_amount(normalized)
        and (_EXPENSE_ACTION_RE.search(normalized) or _EXPENSES_RE.search(normalized))
        and not re.search(r"\b(vente|vendu|vends)\b", normalized, re.IGNORECASE)
    ):
        return IntentResult(AssistantIntent.RECORD_EXPENSE, 0.9, "expense_action")

    if _CREDIT_RE.search(normalized):
        if is_question(normalized) and not has_amount(normalized):
            return IntentResult(AssistantIntent.MANAGE_CREDITS, 0.9, "credit_question")
        if has_amount(normalized) and re.search(r"\b(doit|doivent|credit|dette)\b", normalized, re.IGNORECASE):
            return IntentResult(AssistantIntent.RECORD_SALE, 0.8, "credit_sale")

    if _MOBILE_RE.search(normalized) and is_question(normalized):
        return IntentResult(AssistantIntent.QUERY_MOBILE_MONEY, 0.9, "mobile_money_question")

    if _CA_RE.search(normalized):
        return IntentResult(AssistantIntent.QUERY_SALES, 0.9, "sales_abbreviation")

    if (
        _STOCK_RE.search(normalized)
        and not has_amount(normalized)
        and (_QUERY_VERB_RE.search(normalized) or is_question(normalized))
        and not _EXPENSES_RE.search(normalized)
    ):
        return IntentResult(AssistantIntent.QUERY_STOCK, 0.9, "stock_question")

    if _SUMMARY_RE.search(normalized):
        return IntentResult(AssistantIntent.QUERY_SALES, 0.85, "business_figures")

    if _EARNINGS_RE.search(normalized) and is_question(normalized) and not has_amount(normalized):
        return IntentResult(AssistantIntent.QUERY_SALES, 0.85, "earnings_question")

    if _ADVICE_RE.search(normalized):
        return IntentResult(AssistantIntent.ASK_ADVICE, 0.85, "advice")

    if _EXPLANATION_RE.search(normalized):
        return IntentResult(AssistantIntent.ASK_EXPLANATION, 0.85, "explanation")

    if _BALANCE_RE.search(normalized) and is_question(normalized):
        return IntentResult(AssistantIntent.QUERY_BALANCE, 0.9, "balance_question")

    if _SALES_RE.search(normalized):
        if is_question(normalized) and not _SALE_ACTION_RE.search(normalized.replace("chiffre", "")):
            return IntentResult(AssistantIntent.QUERY_SALES, 0.9, "sales_question")
        if has_amount(normalized):
            return IntentResult(AssistantIntent.RECORD_SALE, 0.9, "sales_action")
        return IntentResult(AssistantIntent.QUERY_SALES, 0.7, "sales_default")

    if has_amount(normalized) and _PRODUCT_SALE_HINT_RE.search(normalized):
        return IntentResult(AssistantIntent.RECORD_SALE, 0.75, "product_sale_pattern")

    if _ANALYSIS_RE.search(normalized):
        return IntentResult(AssistantIntent.ANALYZE_PERFORMANCE, 0.8, "analysis")

    if _EXPENSES_RE.search(normalized):
        if is_question(normalized) and not _EXPENSE_ACTION_RE.search(normalized):
            return IntentResult(AssistantIntent.QUERY_EXPENSES, 0.9, "expenses_question")
        if has_amount(normalized):
            return IntentResult(AssistantIntent.RECORD_EXPENSE, 0.9, "expenses_action")
        return IntentResult(AssistantIntent.QUERY_EXPENSES, 0.7, "expenses_default")

    if has_amount(normalized) and is_question(normalized):
        return IntentResult(AssistantIntent.AMBIGUOUS, 0.4, "amount_without_type")
    if has_amount(normalized):
        return IntentResult(AssistantIntent.AMBIGUOUS, 0.3, "amount_without_type")
    return IntentResult(AssistantIntent.AMBIGUOUS, 0.2, "no_financial_keyword")
