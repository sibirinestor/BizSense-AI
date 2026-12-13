"""Deterministic transaction extraction for Phase 2.

This module intentionally does not depend on an LLM. It exposes a small interface so an
AI-backed extractor can be plugged in later.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from app.models.enums import PaymentMethod, TransactionType
from app.schemas.transaction import ExtractionResult, TransactionOperationDraft
from app.services.french_numbers import _SCALE_AFTER_NUMBER_RE, find_word_amounts

AMOUNT_TOKEN_RE = re.compile(
    # L'alternative « milliers » reste en premier : « 30,000 » est trente mille,
    # pas trente virgule zéro. La seconde accepte les décimales pour « 2,5k ».
    r"(?<!\d)(\d{1,3}(?:[ \u00A0.,]\d{3})+|\d+(?:[.,]\d+)?)(?:\s*(fcfa|f\s*cfa|cfa|f|xof))?(?!\d)",
    re.IGNORECASE,
)
_NEGATIVE_AMOUNT_RE = re.compile(r"(?<![\w\d])[-−]\s*\d+(?:[ \u00A0.,]\d{3})*(?![\d-])")
SPLIT_RE = re.compile(r"\s*(?:[\n;]+|\s+(?:et|puis|ensuite)\s+)\s*", re.IGNORECASE)

_MONTHS = {
    "janvier": 1,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "decembre": 12,
}
_MONTH_DATE_RE = re.compile(
    r"\b(\d{1,2})(?:er)?\s+(" + "|".join(_MONTHS) + r")\b",
    re.IGNORECASE,
)
_NUMERIC_DATE_RE = re.compile(
    r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b"
)
_MONTH_DATE_MASK_RE = re.compile(
    r"\b\d{1,2}(?:er)?\s+(?:" + "|".join(_MONTHS) + r")\b",
    re.IGNORECASE,
)


class TransactionExtractor(Protocol):
    def extract(self, text: str, *, now: datetime | None = None) -> ExtractionResult: ...


@dataclass
class _Candidate:
    text: str
    amount: int
    start: int
    end: int


def _normalize(text: str) -> str:
    text = text.strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[’']", "'", text)
    text = re.sub(r"\s+", " ", text)
    conservative_fixes = (
        (r"\bjai\b", "j'ai"),
        (r"\bm a\b", "m'a"),
        (r"\bje veut\b", "je veux"),
        (r"\bvandu\b", "vendu"),
        (r"\bremboursment\b", "remboursement"),
        (r"\brembourssement\b", "remboursement"),
        (r"\bremboursm\w*\b", "remboursement"),
        (r"\bajd\b", "aujourd'hui"),
        (r"\baujourdhui\b", "aujourd'hui"),
        (r"\bbjr\b", "bonjour"),
        (r"\bslt\b", "salut"),
        (r"\bpr\b", "pour"),
        (r"\bcaise\b", "caisse"),
        (r"\brecettes?\b", "ventes"),
        (r"\brevenus?\b", "ventes"),
        (r"\bgains?\b", "ventes"),
        (r"\bsorties?\b", "depenses"),
        (r"\bthune\b", "argent"),
        (r"\bfric\b", "argent"),
    )
    for pattern, replacement in conservative_fixes:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b(s'il te plait|s'il vous plait|stp|svp|please|merci(?: beaucoup| bien)?)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_for_match(text: str) -> str:
    return _normalize(text)




def _collapse_repeated_words(text: str) -> str:
    """Supprime les répétitions immédiates dues à une transcription vocale hésitante.

    « j'ai j'ai payé trois trois sachets » devient « j'ai payé trois sachets ».
    On ne touche qu'aux répétitions consécutives pour ne pas déformer un message
    volontairement insisté sur deux mots différents.
    """

    words = (text or "").split()
    collapsed: list[str] = []
    # Ne pas confondre une hésitation orale (« trois trois ») avec une
    # expression invalide (« mille mille ») ni avec deux montants répétés.
    protected_repeats = {
        "mille", "millier", "milliers", "million", "millions",
        "milliard", "milliards", "cent", "cents",
    }
    for word in words:
        key = word.lower().strip(".,!?;:")
        if collapsed:
            previous_key = collapsed[-1].lower().strip(".,!?;:")
            if previous_key == key and key not in protected_repeats and not key.isdigit():
                continue
        collapsed.append(word)
    return " ".join(collapsed)

def _parse_amount(raw: str) -> int | None:
    """Montant entier XOF sûr, sinon None (jamais de recollement silencieux).

    REG-C1 résidu : « 30000,5 » ne doit pas devenir 300005. Seuls sont lus :
    l'entier nu, et les milliers à séparateur unique cohérent (premier
    groupe 1-3 chiffres, groupes suivants exactement 3). Toute décimale
    nue ou tout mélange de séparateurs -> None (clarification), aligné sur
    le parseur canonique de la voie vente. Le suffixe « k » (« 2,5k ») est
    traité par l'appelant avant ce repli.
    """
    cleaned = raw.strip().replace("\u00a0", " ").replace(" ", "")
    if not cleaned:
        return None
    separators = {char for char in cleaned if char in ".,"}
    if separators:
        if len(separators) > 1:
            return None
        parts = cleaned.split(separators.pop())
        if not parts[0].isdigit() or not (1 <= len(parts[0]) <= 3):
            return None
        if any(not part.isdigit() or len(part) != 3 for part in parts[1:]):
            return None
        cleaned = "".join(parts)
    if not cleaned.isdigit():
        return None
    try:
        value = int(cleaned)
    except ValueError:
        return None
    if value <= 0:
        return None
    return value


def _mask_dates(text: str) -> str:
    """Évite de confondre une date explicite (20/11) avec un montant."""
    masked = _NUMERIC_DATE_RE.sub(" ", text)
    return _MONTH_DATE_MASK_RE.sub(" ", masked)


def _extract_amounts(text: str) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    masked = _mask_dates(text)
    # Les expressions mixtes (« 30 mille », « 1,5 million ») sont lues par
    # find_word_amounts. On repère leurs bornes pour empêcher le scan numérique
    # de capter le seul « 30 » ou le seul « 500 » de l'expression.
    word_amounts = find_word_amounts(text)
    mixed_spans = [
        (word_amount.start, word_amount.end)
        for word_amount in word_amounts
        if any(char.isdigit() for char in word_amount.text)
    ]
    for match in AMOUNT_TOKEN_RE.finditer(masked):
        raw = match.group(1)
        if any(start <= match.start() and match.end() <= end for start, end in mixed_spans):
            continue
        # Filet de sécurité si les bornes ont été décalées par la normalisation :
        # un nombre suivi immédiatement d'une échelle est déjà traité comme une
        # expression mixte.
        if _SCALE_AFTER_NUMBER_RE.match(masked[match.end():]):
            continue
        amount = _parse_amount(raw)
        # Suffixe « k » des commerçants (« 5k » = 5 000, « 2,5k » = 2 500).
        next_char = masked[match.end(): match.end() + 1].lower()
        after_next = masked[match.end() + 1: match.end() + 2].lower()
        if next_char == "k" and not (after_next.isalpha()):
            compact = raw.replace("\u00a0", " ").replace(" ", "")
            try:
                amount = int(round(float(compact.replace(",", ".")) * 1000))
            except ValueError:
                continue
            if amount <= 0:
                continue
            candidates.append(
                _Candidate(text=raw, amount=amount, start=match.start(), end=match.end() + 1)
            )
            continue
        if amount is None:
            continue
        # Ignore tiny bare numbers likely not money unless explicitly marked currency.
        has_currency = bool(match.group(2))
        if not has_currency and amount < 50:
            continue
        candidates.append(_Candidate(text=raw, amount=amount, start=match.start(), end=match.end()))

    # Les montants dictés en lettres (« quinze mille ») sont fréquents à l'oral.
    # On ignore les doublons si la même valeur a déjà été trouvée en chiffres.
    # Les petits nombres sans devise sont souvent des quantités (« trois sacs »),
    # pas des montants FCFA.
    for word_amount in find_word_amounts(text):
        if word_amount.amount < 50:
            continue
        if any(candidate.amount == word_amount.amount for candidate in candidates):
            continue
        candidates.append(
            _Candidate(text=word_amount.text, amount=word_amount.amount, start=0, end=0)
        )
    return candidates


def _contains_any(text: str, keywords: list[str]) -> bool:
    return any(k in text for k in keywords)


def _contains_word(text: str, keywords: list[str]) -> bool:
    """Cherche des mots entiers, jamais des sous-chaînes.

    « om » (Orange Money) est présent dans « commerçant », « tomates » ou
    « complété » : un matching par sous-chaîne attribuait silencieusement du
    cash à Mobile Money. Les frontières ci-dessous exigent un token complet.
    """
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", text)
        for keyword in keywords
    )


def _detect_payment_method(text: str) -> PaymentMethod:
    mobile = ["momo", "mobile money", "flooz", "tmoney", "t-money", "mix by yas", "wave", "om", "orange money"]
    cash = ["cash", "espece", "especes", "liquide", "en caisse"]
    if _contains_word(text, mobile):
        return PaymentMethod.MOBILE_MONEY
    if _contains_word(text, cash):
        return PaymentMethod.CASH
    return PaymentMethod.UNKNOWN


def _detect_category(text: str, tx_type: TransactionType) -> str | None:
    if tx_type == TransactionType.EXPENSE and _looks_like_merchant_refund(text):
        if _contains_any(text, ["retour", "rapport", "ramene", "repris", "reprendre"]):
            return "retour_vente"
        return "remboursement_sortant"
    category_map = [
        (
            "frais_mobile_money",
            [
                "frais momo",
                "frais mobile money",
                "frais de retrait mobile money",
                "frais de transfert mobile money",
                "commission momo",
                "commission mobile money",
            ],
        ),
        ("transport", ["transport", "taxi", "moto", "carburant", "essence", "gasoil"]),
        ("loyer", ["loyer"]),
        ("electricite", ["electricite", "courant", "energie"]),
        ("eau", ["eau"]),
        ("salaires", ["salaire", "salaires"]),
        ("communication", ["internet", "credit tel", "telephone", "forfait"]),
        ("stock", ["stock", "marchandise", "marchandises", "inventaire", "approvisionnement"]),
        ("fournisseur", ["fournisseur"]),
    ]
    for category, keywords in category_map:
        if _contains_any(text, keywords):
            if tx_type == TransactionType.STOCK_PURCHASE and category == "stock":
                return "stock"
            if tx_type != TransactionType.STOCK_PURCHASE or category != "stock":
                return category
    if tx_type == TransactionType.STOCK_PURCHASE:
        return "stock"
    if tx_type == TransactionType.CREDIT_SALE:
        return "vente_credit"
    if tx_type in {TransactionType.CASH_SALE, TransactionType.MOBILE_MONEY_SALE}:
        return "vente"
    if tx_type == TransactionType.CUSTOMER_REPAYMENT:
        return "remboursement_client"
    if tx_type == TransactionType.SUPPLIER_PAYMENT:
        return "paiement_fournisseur"
    if tx_type == TransactionType.PERSONAL_WITHDRAWAL:
        return "retrait_personnel"
    if tx_type == TransactionType.INTERNAL_TRANSFER:
        return "transfert_interne"
    if tx_type == TransactionType.EXPENSE:
        return "depense"
    return None


def _date_question() -> str:
    return (
        "Je n'ai pas compris la date indiquée. Précise une date passée, "
        "par exemple « hier », « 20/11 » ou « le 20 novembre »."
    )


def _detect_occurred_at(text: str, now: datetime) -> tuple[datetime, str | None]:
    """Retourne la date détectée et une question si une date explicite est invalide.

    Une date explicite ne doit jamais être remplacée silencieusement par la date
    du jour. Les dates futures sont refusées : une opération ne peut pas être
    enregistrée avant d'avoir eu lieu.
    """
    if re.search(
        r"\b(?:demain|lendemain|la\s+semaine\s+prochaine|le\s+mois\s+prochain)\b",
        text,
        re.I,
    ):
        return now, (
            "Cette date est dans le futur. Indique une date passée pour l'opération."
        )
    if "avant-hier" in text or "avant hier" in text:
        return now - timedelta(days=2), None
    if "hier" in text:
        return now - timedelta(days=1), None
    if "aujourd'hui" in text or "aujourd’hui" in text or "ce jour" in text:
        return now, None

    month_match = _MONTH_DATE_RE.search(text)
    if month_match:
        day = int(month_match.group(1))
        month = _MONTHS[month_match.group(2).lower()]
        try:
            candidate = now.replace(year=now.year, month=month, day=day)
        except ValueError:
            return now, _date_question()
        if candidate.date() > now.date():
            return now, "Cette date est dans le futur. Indique une date passée pour l'opération."
        return candidate, None

    numeric_match = _NUMERIC_DATE_RE.search(text)
    if numeric_match:
        day = int(numeric_match.group(1))
        month = int(numeric_match.group(2))
        raw_year = numeric_match.group(3)
        year = now.year if raw_year is None else int(raw_year)
        if raw_year is not None and len(raw_year) == 2:
            year += 2000
        try:
            candidate = now.replace(year=year, month=month, day=day)
        except ValueError:
            return now, _date_question()
        if candidate.date() > now.date():
            return now, "Cette date est dans le futur. Indique une date passée pour l'opération."
        return candidate, None

    return now, None


def _extract_name_after_keywords(text: str, keywords: list[str]) -> str | None:
    # Very conservative name extraction: capture 1-3 words after keyword.
    ntext = _normalize_for_match(text)
    for kw in keywords:
        m = re.search(rf"\b{re.escape(_normalize_for_match(kw))}\s+([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){{0,2}})", ntext, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip(" .,!?:;")
            lowered = _normalize(candidate)
            stopwords = {"me", "m", "nous", "a", "au", "aux", "pour", "de", "du", "le", "la", "les", "un", "une", "cash", "momo", "me doit"}
            if lowered in stopwords:
                continue
            cleaned = _clean_person_name(candidate)
            if cleaned:
                return cleaned
    return None


def _detect_customer_name(text: str, tx_type: TransactionType) -> str | None:
    # "Kossi me doit ..." / "remboursement de Kossi" / "vente a credit a Kossi"
    ntext = _normalize_for_match(text)
    patterns = [
        r"\b([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})\s+me\s+doit\b",
        # « Kossi m'a remboursé » : le pronom élidé ne doit pas cacher le nom.
        r"\b([a-z][a-z\-']+)\s+m'?a\s+rembourse\b",
        r"\b([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})\s+a\s+rembourse\b",
        # « Kossi a payé sa dette de 5 000 » : le nom précède le verbe payer.
        r"\b([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})\s+a\s+(?:paye|regle)\s+sa\s+dette\b",
        r"\b([a-z][a-z\-']+)\s+m'?a\s+(?:paye|regle|remis|rendu)\b[^.]*\b(?:dette|devait)\b",
        r"\b([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})\s+m'?a\s+(?:remis|rendu)\b[^.]*\b(?:dette|devait)\b",
        r"\bremboursement\s+(?:de|du|d')\s*([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})",
        r"\bcredit\s+(?:a|au|pour)\s+([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})",
        # « vendu à crédit 10 000 à Koffi » : le nom vient après le montant.
        r"\bcredit\b[^.]*\b(?:a|au|pour)\s+([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})",
        # Réponse à la question « quel client ? » sous forme de phrase complète
        # (« Le nom du client, c'est Moussa ») : sans ces motifs, le nom est
        # perdu et la même question est reposée (vu en réel le 10/12/2026).
        r"\bnom\s+du\s+client\s*(?:,\s*)?(?:c\s*'?est|est)?\s*[:\-]?\s*([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})",
        r"\bclient\s*(?:,\s*)?(?:c\s*'?est|est)\s+([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})",
        r"\bclient\s+([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})",
    ]
    for pattern in patterns:
        m = re.search(pattern, ntext, re.IGNORECASE)
        if m:
            name = m.group(1).strip(" .,!?:;")
            # « un client m'a rembourse » ne contient aucun nom : le pronom et
            # le verbe ne doivent jamais devenir un client.
            if _normalize(name) in {
                "client",
                "un",
                "une",
                "cash",
                "momo",
                "flooz",
                "tmoney",
                "m'a rembourse",
                "ma rembourse",
                "m a rembourse",
                "me doit",
            }:
                continue
            cleaned = _leading_person_name(name)
            if cleaned:
                return cleaned
    if tx_type in {TransactionType.CREDIT_SALE, TransactionType.CUSTOMER_REPAYMENT}:
        candidate = _extract_name_after_keywords(ntext, ["client", "de", "du"])
        # Un nom de produit courant n'est jamais un client (« sac de riz »).
        if candidate and _normalize(candidate) in {
            "riz", "sac", "paquet", "bidon", "carton", "huile", "lait",
            "sucre", "farine", "eau", "pain", "savon", "ciment", "bouteille",
        }:
            return None
        return candidate
    return None


_NAME_FILLER_WORDS = {
    # Verbes de l'opération : « Kossi rembourse 5 000 » ne fait pas de
    # « rembourse » un nom de famille.
    "rembourse",
    "remboursement",
    "remis",
    "rendu",
    "encore",
    "recu",
    "doit",
    "doivent",
    "devra",
    "paye",
    "paie",
    "regle",
    "verse",
    "en",
    "au",
    "aux",
    "a",
    "chez",
    "de",
    "du",
    "le",
    "la",
    "les",
    "mon",
    "ma",
    "mes",
    "un",
    "une",
    # « Un client me doit… » ne contient aucun nom : « client » seul ne doit
    # jamais devenir le nom du client dans l'aperçu.
    "client",
    "cliente",
    "cash",
    "espece",
    "especes",
    "liquide",
    "momo",
    "mobile",
    "money",
    "flooz",
    "tmoney",
}


# Pronoms en tête de candidat : « le client m'a payé… » ne doit pas produire
# un client nommé « M'a ». Ils sont ignorés tant qu'aucun nom n'a commencé.
_LEADING_PRONOUN_TOKENS = {"me", "m'a", "ma", "m", "il", "elle", "lui"}


def _clean_person_name(raw: str) -> str | None:
    tokens = raw.split()
    while tokens and _normalize(tokens[0]) in _LEADING_PRONOUN_TOKENS:
        tokens.pop(0)
    words = [w for w in tokens if _normalize(w) not in _NAME_FILLER_WORDS]
    if not words:
        return None
    return " ".join(w.capitalize() for w in words)


def _leading_person_name(raw: str) -> str | None:
    """« kossi en mobile » → « Kossi » : s'arrête au premier mot non nominal."""
    words: list[str] = []
    for word in raw.split():
        normalized_word = _normalize(word)
        if normalized_word in _NAME_FILLER_WORDS or (
            not words and normalized_word in _LEADING_PRONOUN_TOKENS
        ):
            if words:
                break
            continue
        words.append(word.capitalize())
    return " ".join(words) or None


def _detect_supplier_name(text: str) -> str | None:
    ntext = _normalize_for_match(text)
    patterns = [
        r"\bfournisseur\s+([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})",
        r"\bpaye\s+(?:au\s+)?fournisseur\s+([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,2})",
    ]
    for pattern in patterns:
        m = re.search(pattern, ntext, re.IGNORECASE)
        if m:
            name = _clean_person_name(m.group(1).strip(" .,!?:;"))
            if name:
                return name
    return None


_CASH_ACCOUNT_TOKENS = ["cash", "espece", "especes", "caisse", "liquide"]
_MOBILE_MONEY_ACCOUNT_TOKENS = [
    "momo",
    "mobile money",
    "flooz",
    "tmoney",
    "t-money",
    "wave",
    "orange money",
]


def _detect_transfer_accounts(text: str) -> tuple[str | None, str | None]:
    """Infer transfer direction from the order in which both accounts are mentioned."""
    cash_positions = [text.find(token) for token in _CASH_ACCOUNT_TOKENS if token in text]
    momo_positions = [text.find(token) for token in _MOBILE_MONEY_ACCOUNT_TOKENS if token in text]
    if not cash_positions or not momo_positions:
        return None, None
    if min(cash_positions) < min(momo_positions):
        return "cash", "mobile_money"
    return "mobile_money", "cash"


def _looks_like_transfer(text: str) -> bool:
    if _contains_any(text, ["transfert", "transferer", "transfere", "deplace"]) and _contains_any(
        text,
        ["cash", "espece", "especes", "caisse", "momo", "flooz", "tmoney", "mobile money", "compte"],
    ):
        return True
    # « J'ai retiré 5 000 de Flooz pour mettre dans la caisse » : les deux
    # comptes sont nommés avec un verbe de déplacement — c'est un transfert
    # interne, pas un retrait personnel (qui ne cite qu'un seul compte).
    has_cash = _contains_any(text, _CASH_ACCOUNT_TOKENS)
    has_momo = _contains_any(text, _MOBILE_MONEY_ACCOUNT_TOKENS)
    has_transfer_verb = _contains_any(
        text,
        ["retire", "retirer", "mis", "mettre", "verse", "depose", "envoye", "envoyer"],
    )
    if has_cash and has_momo and has_transfer_verb:
        return True
    # « J'ai envoyé l'argent du cash vers le mobile money » désigne deux
    # comptes et un verbe d'envoi. « l'argent » seul ne suffit pas sans les
    # deux sources + destination explicites vérifiées ci-dessus.
    return has_cash and has_momo and _contains_any(text, ["j'ai envoye", "j ai envoye", "j'ai envoyer", "j ai envoyer"])


def _looks_like_ambiguous_credit_direction(text: str) -> bool:
    """Achat + « à crédit » : faut-il payer le fournisseur ou créer une dette client ?"""
    normalized = _normalize_for_match(text)
    if not _contains_any(normalized, ["credit", "dette"]):
        return False
    purchase = _contains_any(
        normalized,
        ["achete", "acheter", "achat", "j'ai pris", "j ai pris", "marchandise", "marchandises", "stock"],
    )
    if not purchase:
        return False
    customer_sale = _contains_any(
        normalized,
        [
            "vendu", "vendre", "vente", "vdu",
            "client a pris", "le client a pris", "un client a pris",
            "a pris la marchandise", "pris la marchandise a credit",
            "marchandise vendue", "marchandises vendues",
        ],
    )
    return not customer_sale


def _looks_like_credit_sale(text: str) -> bool:
    return _contains_any(text, ["a credit", "au credit", "credit", "dette", "me doit", "il me doit", "elle me doit"])


def _looks_like_merchant_refund(text: str) -> bool:
    """La boutique rembourse un client (sortie d'argent), à ne pas confondre
    avec un remboursement reçu d'un client (entrée). Détecté avant le
    remboursement client générique dans `_detect_transaction_type`."""
    # Impératif explicite : « Rends-lui ses 5 000 » = sortie boutique,
    # pas remboursement reçu ni nouvelle vente.
    if re.search(r"\b(?:rends|rend)(?:-|\s+)lui\b", text):
        return True
    # Sujet commerçant explicite : « j'ai remboursé Awa », « je lui ai rendu l'argent ».
    if re.search(
        r"\bj'?ai\s+(?:rembours|rendu\s+l'?argent|refait\s+le\s+remboursement)",
        text,
    ):
        return True
    if re.search(r"\bje\s+(?:rembourse|rembours|refais\s+le\s+remboursement)\b", text):
        return True
    # Après découpage d'un message multi-opérations, le « J'ai » initial est
    # retiré : « vendu 25 000 et remboursé 5 000 à un client » produit le
    # fragment « remboursé 5 000 à un client ». Sans cette règle, il était
    # classé comme un remboursement *reçu* (entrée) au lieu d'une sortie.
    # On exclut explicitement les formes où le client est le sujet
    # (« Koffi m'a remboursé », « remboursé par Koffi »).
    if re.match(r"\s*rembours[eé]\b", text) and not re.search(
        r"\b(?:m'a|m'ont|me|par)\b", text
    ):
        return True
    # Retour de marchandise + remboursement/rendu : le sens est la sortie boutique.
    has_return = _contains_any(text, ["retour", "rapport", "ramene", "repris", "reprendre"])
    has_refund = _contains_any(text, ["rembours", "rembourse", "rendu", "refait"])
    return has_return and has_refund


def _looks_like_repayment(text: str) -> bool:
    if _contains_any(text, ["rembourse", "remboursement", "a paye sa dette", "regle sa dette"]):
        return True
    # « Koffi m'a remis 5 000 sur sa dette » : verbe de remise + référence
    # explicite à la dette = remboursement. Sans référence à la dette,
    # « remis » reste une simple remise de paiement (fournisseur, etc.).
    if _contains_any(text, ["remis", "rendu", "verse"]) and _contains_any(
        text, ["devait", "dette", "me doit", "sa dette"]
    ):
        return True
    # « J'ai reçu 5 000 sur Flooz pour une ancienne dette » : le canal
    # d'encaissement ne transforme pas la dette existante en nouvelle vente.
    receipt = _contains_any(text, ["recu", "recois", "recoit", "encaisse"])
    old_debt = _contains_any(
        text,
        ["ancienne dette", "dette ancienne", "sa dette", "sa creance", "me doit", "devait"],
    )
    if receipt and old_debt:
        return True
    # « Le client m'a payé les 10 000 qu'il me devait » : verbe de paiement
    # + référence à la dette = remboursement, même sans le mot « rembourser ».
    return _contains_any(
        text,
        ["paye", "paie", "regle", "remis", "rendu", "verse", "complete", "rempli"],
    ) and _contains_any(text, ["devait", "dette", "me doit", "sa dette", "sa creance"])


_CLIENT_PARTIAL_PAYMENT_RE = re.compile(
    r"\b(?:client|cliente|gars|homme|femme|dame|madame|monsieur|[a-z][a-z\-']+)"
    r"\s+(?:n'?a\s+(?:paye|regle|verse)\s+que|a\s+(?:paye|regle|verse)\s+une\s+partie)\b",
    re.IGNORECASE,
)
_CLIENT_PAID_CORRECTION_RE = re.compile(
    r"\b(?:client|cliente|gars|homme|femme|dame|madame|monsieur|[a-z][a-z\-']+)"
    r"\s+a\s+paye\b.*\d.*\b(?:pas|non)\b",
    re.IGNORECASE,
)
_CLIENT_PAID_RE = re.compile(
    r"\b(?:client|cliente|gars|homme|femme|dame|madame|monsieur|[a-z][a-z\-']+)"
    r"\s+(?:m'?a\s+(?:paye|regle|verse|donne)|a\s+(?:paye|regle|verse|donne))\b",
    re.IGNORECASE,
)
_RECEIVED_FROM_CLIENT_RE = re.compile(
    r"\bj'?ai\s+recu\b.*\d.*\s+"
    r"(?:du\s+client|de\s+la\s+cliente|d'un\s+client|d'une\s+cliente|du\s+gars)\b",
    re.IGNORECASE,
)
_REMAINING_PAYMENT_RE = re.compile(
    r"\bil\s+reste\s+.*\d.*\s+a\s+payer\b",
    re.IGNORECASE,
)
_DEBT_REFERENCE_TOKENS = (
    "dette",
    "devait",
    "me doit",
    "sa creance",
    "rembourse",
    "remboursement",
)


def looks_like_client_partial_payment(
    text: str, *, allow_debt_reference: bool = True
) -> bool:
    """« Le client n'a payé que 15 000 » décrit un paiement partiel.

    Ce n'est ni une dépense de la boutique ni, sans contexte, une correction
    du montant de la vente. Avec une référence explicite à une dette, le
    chemin remboursement existant reste prioritaire.
    """
    normalized = _normalize_for_match(text or "")
    partial = _CLIENT_PARTIAL_PAYMENT_RE.search(normalized)
    corrected = _CLIENT_PAID_CORRECTION_RE.search(normalized)
    if not (partial or corrected):
        return False
    if not allow_debt_reference and _contains_any(
        normalized, list(_DEBT_REFERENCE_TOKENS)
    ):
        return False
    return True


def looks_like_ambiguous_incoming_payment(text: str) -> bool:
    """Paiement entrant sans origine : ne jamais inventer dépense ou vente.

    La clarification ne choisit pas entre vente, remboursement, paiement
    partiel, apport, etc. ; elle demande uniquement la nature et le contexte.
    Les formulations déjà routées explicitement vers remboursement ou
    remboursement sortant restent prioritaires.
    """
    normalized = _normalize_for_match(text or "")
    if not _extract_amounts(normalized):
        return False
    if _looks_like_repayment(normalized) or _looks_like_merchant_refund(normalized):
        return False
    if looks_like_client_partial_payment(text, allow_debt_reference=False):
        return False
    return bool(
        _CLIENT_PAID_RE.search(normalized)
        or _RECEIVED_FROM_CLIENT_RE.search(normalized)
    )


def _looks_like_supplier_payment(text: str) -> bool:
    has_supplier = "fournisseur" in text
    has_payment = _contains_any(text, ["paye", "payer", "paie", "regle", "regler", "verse", "versement", "remis"])
    return has_supplier and has_payment


def _looks_like_stock_purchase(text: str) -> bool:
    if _contains_any(text, ["achat stock", "acheter stock", "achat de stock", "stock", "stocks", "sachet", "sachets", "marchandise", "marchandises", "inventaire", "approvisionnement", "reapprovisionnement"]):
        return True
    has_purchase_item = _contains_any(
        text,
        ["sac", "sacs", "paquet", "paquets", "carton", "cartons", "bidon", "bidons", "marchandise", "marchandises", "stock"],
    )
    # « J'ai pris 3 cartons chez le fournisseur » = réapprovisionnement,
    # pas vente ni prise dans le stock. Sans explicit purchase source/context,
    # un simple « j'ai pris » reste ambigu et n'est pas forcé en achat.
    if (
        _contains_any(text, ["j'ai pris", "j ai pris"])
        and has_purchase_item
        and _contains_any(text, ["fournisseur", "chez le fournisseur", "chez un fournisseur", "approvisionnement"])
    ):
        return True
    # « acheté 10 sacs à 4000 » est un approvisionnement. Le verbe d'achat est
    # obligatoire : « vendu 2 sacs » reste une vente.
    return bool(
        re.search(
            r"\b(?:achete|acheter|achat)\b[^.]*\b(?:sacs?|paquets?|cartons?|bidons?|bouteilles?|kilos?|kg|litres?)\b",
            text,
        )
    )


def _looks_like_personal_withdrawal(text: str) -> bool:
    if _contains_any(
        text,
        [
            "retrait personnel",
            "pour moi",
            "usage personnel",
            "j'ai retire",
            "j ai retire",
            "retrait pour moi",
            "besoins personnels",
            "pour mes besoins",
            "depenses personnelles",
            "dépenses personnelles",
        ],
    ):
        return True
    # « J'ai pris 5 000 dans la caisse pour mes besoins personnels » :
    # l'argent sort de la caisse pour le commerçant, pas pour le commerce.
    return "caisse" in text and (
        "j'ai pris" in text or "j ai pris" in text or "j'ai pri" in text
    ) and ("personnel" in text or "pour moi" in text)


def _looks_like_owner_contribution(text: str) -> bool:
    return _contains_any(
        text,
        [
            "apport",
            "apport proprietaire",
            "apport propriétaire",
            "apport de capital",
            "mise de fonds",
            "j'ai fait un apport",
            "j ai fait un apport",
        ],
    )


def _looks_like_sale(text: str) -> bool:
    # « J'ai fait une dépense de 18 000 » : le mot dépense explicite l'emporte
    # sur le « j'ai fait » générique, sinon une dépense dictée devient une
    # vente cash (vu en réel le 10/12/2026). Un vrai verbe de vente
    # (« vendu », « vente », « encaissé ») reste prioritaire.
    if _contains_any(text, ["depense"]) and not _contains_any(
        text, ["vendu", "vendre", "vente", "encaisse", "encaissement"]
    ):
        return False
    # « J'ai reçu 20 000 sur TMoney » décrit un encaissement de vente. Les
    # remboursements et les ventes à crédit sont détectés avant, donc ce motif
    # ne les capture pas.
    return _contains_any(
        text,
        [
            "vendu",
            "vendre",
            "vente",
            "vdu",
            "j'ai vendu",
            "j ai vendu",
            "j'ai fait",
            "j ai fait",
            "encaisse",
            "encaissement",
            "recu",
            "reçu",
            "recois",
            "reçois",
        ],
    )


def _looks_like_expense(text: str) -> bool:
    return _contains_any(text, ["depense", "depense", "paye", "payer", "achete", "achat", "frais", "facture"])


# REG-M4 : « acheté + nom singulier inconnu » (« acheté un ticket à 1000 »)
# ne doit jamais être classé silencieusement en dépense : le nom peut être
# une marchandise (stock) comme une fourniture consommée (dépense). Aucun
# lexique du nom précis (« ticket »…) n'est codé en dur : seuls les noms
# déjà connus des lexiques dépense/stock existants excluent la clarification.
_AMBIGUOUS_PURCHASE_RE = re.compile(
    r"\b(?:achete|acheter|achat)\b\s+(?:un|une|le|la)\s+([a-z][a-z\-']+)\b"
)
_KNOWN_EXPENSE_NOUNS = {
    "transport", "taxi", "moto", "carburant", "essence", "gasoil", "loyer",
    "electricite", "courant", "internet", "forfait", "telephone", "salaire",
    "eau", "facture", "frais", "depense",
}
_KNOWN_STOCK_NOUNS = {
    "sac", "paquet", "carton", "bidon", "bouteille", "kilo", "kg", "litre",
    "sachet", "marchandise", "stock", "inventaire", "piece", "denree",
}
_NON_ITEM_NOUNS = {"cash", "momo", "mobile", "argent", "compte", "minute"}


def _looks_like_ambiguous_purchase(text: str) -> bool:
    """Achat d'un nom singulier inconnu, sans lexique dépense/stock (texte normalisé)."""

    if _looks_like_stock_purchase(text):
        return False
    match = _AMBIGUOUS_PURCHASE_RE.search(text)
    if not match:
        return False
    noun = match.group(1).strip("'")
    # Nom singulier uniquement : « acheté 3 000 de tomates » garde son
    # classement dépense historique (pas d'article indéfini + nom, pluriel).
    if len(noun) < 3 or noun.endswith("s"):
        return False
    if noun in _KNOWN_EXPENSE_NOUNS or noun in _KNOWN_STOCK_NOUNS or noun in _NON_ITEM_NOUNS:
        return False
    # Lexique dépense explicite quelque part dans le fragment : pas d'ambiguïté.
    if _contains_any(text, ["depense", "frais", "facture"]):
        return False
    if _contains_word(text, sorted(_KNOWN_EXPENSE_NOUNS)):
        return False
    return True


def _detect_transaction_type(text: str, payment_method: PaymentMethod) -> TransactionType | None:
    if _looks_like_transfer(text):
        return TransactionType.INTERNAL_TRANSFER
    if _looks_like_merchant_refund(text):
        # La boutique rend de l'argent (ex. retour de marchandise) : sortie,
        # enregistrée en dépense catégorisée — jamais comme un encaissement.
        return TransactionType.EXPENSE
    if _looks_like_repayment(text):
        return TransactionType.CUSTOMER_REPAYMENT
    if _looks_like_credit_sale(text) and not _looks_like_repayment(text):
        return TransactionType.CREDIT_SALE
    if _looks_like_supplier_payment(text):
        return TransactionType.SUPPLIER_PAYMENT
    if _looks_like_stock_purchase(text):
        return TransactionType.STOCK_PURCHASE
    if _looks_like_personal_withdrawal(text):
        return TransactionType.PERSONAL_WITHDRAWAL
    if _looks_like_owner_contribution(text):
        return TransactionType.OWNER_CONTRIBUTION
    if _looks_like_sale(text):
        if payment_method == PaymentMethod.MOBILE_MONEY:
            return TransactionType.MOBILE_MONEY_SALE
        if payment_method == PaymentMethod.CASH:
            return TransactionType.CASH_SALE
        # Ambiguous sale payment method: default to cash sale? No, ask clarification.
        return TransactionType.CASH_SALE
    # Poste de dépense nommé seul (« transport 700 ») : le nom du poste suffit.
    if _contains_any(
        text,
        ["transport", "taxi", "carburant", "essence", "gasoil", "loyer",
         "electricite", "courant", "internet", "forfait", "telephone"],
    ):
        return TransactionType.EXPENSE
    if _looks_like_expense(text):
        return TransactionType.EXPENSE
    return None


def _labeled_stock_total(normalized: str) -> int | None:
    """Total explicitement étiqueté (« , total 40000 ») d'un achat de stock.

    Sur une facture dictée/extraitée, prix unitaire + total étiqueté ne sont
    pas ambiguës : le total étiqueté est le montant de l'opération."""
    m = re.search(r"\btotal\b[^0-9]{0,12}(\d[\d\s.,]*\d|\d+)", normalized)
    if not m:
        return None
    return _parse_amount(m.group(1))


def _stock_purchase_total(normalized: str, fallback: int) -> int:
    """« acheté 10 sacs de riz à 4000 » → total 10 × 4000 (hors total explicite)."""
    labeled = _labeled_stock_total(normalized)
    if labeled is not None:
        return labeled
    if _contains_any(normalized, ["au total", "en tout"]):
        return fallback
    m = re.search(
        r"\b(\d{1,4})\s+(?:sacs?|paquets?|cartons?|bidons?|bouteilles?|pieces?|kilos?|kg|litres?)\b[^.]*?\ba\s+(\d[\d\s.,]*\d|\d+)",
        normalized,
    )
    if not m:
        return fallback
    qty = int(m.group(1))
    unit = _parse_amount(m.group(2))
    return qty * unit if unit else fallback


def _generic_sale_total(fragment: str, fallback: int) -> int:
    """Total d'une vente générique depuis la phrase produit, quand il est clair.

    Utilisé par le chemin multi-opérations : « vendu 2 sacs à 1500 chacun »
    vaut 3000, jamais le seul prix unitaire. Ambiguïté ou échec de lecture =
    montant générique inchangé (l'aperçu reste à confirmer)."""
    try:
        from app.ai.sale_extraction import parse_product_phrase

        line = parse_product_phrase(fragment)
    except Exception:  # noqa: BLE001 - le repli générique ne doit jamais planter
        return fallback
    if line is None or line.price_ambiguous:
        return fallback
    if line.line_total is not None:
        return line.line_total
    if line.quantity is not None and line.unit_price is not None:
        return int(line.quantity * line.unit_price)
    return fallback


def has_negative_amount(text: str | None) -> bool:
    return bool(_NEGATIVE_AMOUNT_RE.search(text or ""))


def looks_like_new_transaction(text: str) -> bool:
    """Indique si un message décrit une nouvelle opération complète.

    Utilisé pour ne pas fusionner une nouvelle opération avec une clarification
    laissée en attente par l'utilisateur.
    """
    if not _extract_amounts(text):
        return False
    normalized = _normalize_for_match(text)
    return _detect_transaction_type(normalized, _detect_payment_method(normalized)) is not None


def _needs_clarification_for_type(text: str, tx_type: TransactionType, payment_method: PaymentMethod, amount: int | None) -> tuple[bool, str | None]:
    if amount is None or amount <= 0:
        return True, "Quel est le montant exact en FCFA de l'opération ?"
    if tx_type in {TransactionType.CASH_SALE, TransactionType.MOBILE_MONEY_SALE} and _looks_like_sale(text):
        if payment_method == PaymentMethod.UNKNOWN and not _contains_any(_normalize(text), ["cash", "espece", "especes", "liquide", "momo", "mobile money", "flooz", "tmoney", "wave", "orange money"]):
            return True, "Cette vente a été encaissée en cash ou en mobile money ?"
    if tx_type == TransactionType.CREDIT_SALE:
        customer = _detect_customer_name(text, tx_type)
        if not customer:
            return True, "Quel est le nom du client pour cette vente à crédit ?"
    if tx_type == TransactionType.CUSTOMER_REPAYMENT:
        customer = _detect_customer_name(text, tx_type)
        if not customer:
            return True, "Quel client a effectué ce remboursement ?"
    if tx_type == TransactionType.INTERNAL_TRANSFER:
        # Need explicit source and destination accounts.
        source, destination = _detect_transfer_accounts(text)
        if not (source and destination):
            return True, "Précise le transfert : de quel compte vers quel compte (cash ou mobile money) ?"
    if tx_type == TransactionType.SUPPLIER_PAYMENT and payment_method == PaymentMethod.UNKNOWN:
        return True, "Ce paiement fournisseur a été fait en cash ou en mobile money ?"
    if tx_type == TransactionType.STOCK_PURCHASE and payment_method == PaymentMethod.UNKNOWN:
        return True, "Cet achat de stock a été payé en cash ou en mobile money ?"
    if tx_type == TransactionType.EXPENSE and _looks_like_ambiguous_purchase(text):
        # REG-M4 : nature inconnue — dépense ou achat de stock ? Jamais de
        # classement silencieux en dépense pour un nom singulier inconnu.
        return True, "S'agit-il d'une dépense ou d'un achat de stock ? Dis-moi la nature de cet achat."
    if tx_type == TransactionType.EXPENSE and payment_method == PaymentMethod.UNKNOWN and _looks_like_expense(text):
        # For expenses, payment method matters for cash impact; ask when not explicit.
        return True, "Cette dépense a été payée en cash ou en mobile money ?"
    if tx_type == TransactionType.PERSONAL_WITHDRAWAL and payment_method == PaymentMethod.UNKNOWN:
        return True, "Ce retrait personnel a été fait depuis le cash ou le mobile money ?"
    return False, None


_PAYMENT_PRECISION_START_RE = re.compile(
    r"^(?:j'?ai\s+)?(?:paye|paie|regle|verse|remis)\b", re.IGNORECASE
)
_OPERATION_NOUNS = (
    "transport", "taxi", "carburant", "essence", "gasoil", "loyer",
    "electricite", "courant", "internet", "forfait", "telephone",
    "fournisseur", "stock", "marchandise", "salaire", "facture", "eau",
    "frais", "dette", "devait", "rembourse", "transfert", "retrait",
    "achat", "vente", "vendu", "credit",
)


def _is_payment_precision_only(fragment: str) -> bool:
    """« payé 40 000 en cash » précise le règlement, ce n'est pas un 2e fait."""
    normalized = _normalize_for_match(fragment)
    if not _PAYMENT_PRECISION_START_RE.match(normalized):
        return False
    return not _contains_any(normalized, list(_OPERATION_NOUNS))


def _estimated_total_for_fragment(fragment: str) -> int | None:
    amounts = _extract_amounts(fragment)
    if not amounts:
        return None
    normalized = _normalize_for_match(fragment)
    base = amounts[0].amount
    tx_type = _detect_transaction_type(normalized, PaymentMethod.UNKNOWN)
    if tx_type == TransactionType.STOCK_PURCHASE:
        return _stock_purchase_total(normalized, base)
    if tx_type in {TransactionType.CASH_SALE, TransactionType.MOBILE_MONEY_SALE}:
        return _generic_sale_total(fragment, base)
    return base


def _split_operations(text: str) -> list[str]:
    # Dictée vocale : les phrases s'enchaînent sans « et » ni point de ponctuation
    # fiable (« …en espèces j'ai acheté… »). On coupe aussi sur les frontières
    # de phrases et sur la répétition d'un verbe d'opération après un moyen
    # de paiement, sinon tout le message devient une seule opération fausse.
    _sentence_parts = re.split(
        r"(?<=[.!?])\s+(?=(?:j['’]ai|je|il|elle|on)\s+(?:ai\s+|a\s+|ont\s+)?"
        r"(?:vendu|achet[ée]|pay[ée]|pris|rembours\w*|d[ée]pense|retir[ée]|transf[ée]r[ée]|envoy[ée])\b"
        r"|(?:transport|loyer|electricite|fournisseur|stock|marchandise)\b)",
        text,
        flags=re.IGNORECASE,
    )
    _verb_parts: list[str] = []
    _verb_start_re = re.compile(
        r"(?:j['’]ai|je)\s+(?:ai\s+)?(?:vendu|achet[ée]|pay[ée])\b", re.IGNORECASE
    )
    for _part in _sentence_parts:
        _starts = [
            _m.start()
            for _m in _verb_start_re.finditer(_part)
            if _m.start() > 0
            and re.search(
                r"(?:espèces|cash|mobile money|fcfa|francs)\W{0,3}$",
                _part[max(0, _m.start() - 30) : _m.start()],
                re.IGNORECASE,
            )
        ]
        _prev = 0
        for _start in _starts:
            _verb_parts.append(_part[_prev:_start])
            _prev = _start
        _verb_parts.append(_part[_prev:])
    raw_parts: list[str] = []
    for _part in _verb_parts:
        raw_parts.extend(
            p.strip(" .,!?:;\n\t") for p in SPLIT_RE.split(_part) if p.strip(" .,!?:;\n\t")
        )
    if len(raw_parts) <= 1:
        raw_parts = [text.strip()]
    # Virgules parlées (« vendu 2 sacs à 1500, transport 500 cash ») : un nouveau
    # fragment commence quand le segment a son propre montant et que le
    # fragment courant en a déjà un. Les virgules de montants (« 2,5k ») restent
    # dans le fragment courant car le segment seul n'a pas de montant exploitable.
    expanded: list[str] = []
    numeric_comma_marker = "\x00"
    for part in raw_parts:
        # Les virgules décimales (« 1,5 million », « 2,5k ») ne sont pas des
        # séparateurs de clauses. On les protège avant de scanner les virgules,
        # sinon « 1,5 million » est recollé « 1, 5 million » et change de montant.
        masked_part = re.sub(r"(?<=\d),(?=\d)", numeric_comma_marker, part)
        segments = [s.strip() for s in masked_part.split(",") if s.strip()]
        if len(segments) <= 1:
            expanded.append(part.replace(numeric_comma_marker, ","))
            continue
        current = ""
        for segment in segments:
            seg_norm = _normalize_for_match(segment.replace(numeric_comma_marker, ","))
            # Nouveau fragment seulement si le segment COMMENCE par une autre
            # opération (poste de dépense, stock, transfert, remboursement,
            # nouvelle vente) — jamais une simple précision de la même
            # opération (« le client me doit encore 10 000 », « payé 36 000 »).
            _head_words = seg_norm.split()[:3]
            starts_other_op = any(
                _contains_any(" ".join(_head_words), [starter])
                for starter in (
                    "transport", "taxi", "carburant", "essence", "loyer",
                    "electricite", "courant", "internet", "forfait", "telephone",
                    "fournisseur", "stock", "marchandise", "transfert", "retrait",
                    "rembours", "achete", "vendu", "vdu", "vente",
                )
            )
            # « payé 2 mille de transport » ou « acheté 3 sacs » démarre une
            # nouvelle opération, mais « payé 40 000 » reste une précision de
            # paiement de l'opération précédente.
            if not starts_other_op and re.match(
                r"^(?:j'?ai\s+)?(?:paye|paie|achete|achat|acheter)\b", seg_norm
            ):
                starts_other_op = _contains_any(
                    seg_norm,
                    [
                        "transport", "taxi", "carburant", "essence", "gasoil",
                        "loyer", "electricite", "courant", "internet", "forfait",
                        "telephone", "fournisseur", "stock", "marchandise",
                        "salaire", "salaire", "facture", "eau", "frais",
                    ],
                )
            # « Koffi m'a remis 5 mille sur sa dette » est un remboursement,
            # pas une précision de la vente précédente.
            if not starts_other_op and "remis" in seg_norm and _contains_any(
                seg_norm, ["dette", "devait", "me doit", "sa dette"]
            ):
                starts_other_op = True
            plain_segment = segment.replace(numeric_comma_marker, ",")
            if (
                current
                and starts_other_op
                and _extract_amounts(plain_segment)
                and _extract_amounts(current.replace(numeric_comma_marker, ","))
            ):
                expanded.append(current.replace(numeric_comma_marker, ","))
                current = segment
            else:
                current = f"{current}, {segment}" if current else segment
        if current:
            expanded.append(current.replace(numeric_comma_marker, ","))

    # « acheté 10 sacs à 4000 et payé 40 000 » : le second fragment ne crée
    # pas une dépense supplémentaire, il confirme le règlement du premier.
    # S'il correspond au total estimé, on le retire. S'il ne correspond pas,
    # on renvoie le message entier pour clarification plutôt que d'inventer
    # deux opérations.
    merged: list[str] = []
    for part in expanded:
        if merged and _is_payment_precision_only(part):
            part_amounts = _extract_amounts(part)
            estimated = _estimated_total_for_fragment(merged[-1])
            if (
                len(part_amounts) == 1
                and estimated is not None
                and part_amounts[0].amount == estimated
            ):
                continue
            return [text.strip()]
        merged.append(part)
    expanded = merged

    # Keep only parts that look like operation fragments; if split is noisy, fallback to full text.
    plausible = [p for p in expanded if _extract_amounts(p) or _detect_transaction_type(_normalize_for_match(p), PaymentMethod.UNKNOWN)]
    return plausible if plausible else [text.strip()]


def _has_explicit_date(text: str) -> bool:
    """Vrai si le fragment porte lui-même une date (absolue ou relative)."""
    normalized = _normalize_for_match(text)
    if re.search(
        r"\b(?:avant[- ]hier|hier|aujourd'hui|ce jour)\b", normalized, re.IGNORECASE
    ):
        return True
    return bool(_MONTH_DATE_RE.search(normalized) or _NUMERIC_DATE_RE.search(normalized))


def _build_operation(
    fragment: str,
    amount: int,
    index: int,
    now: datetime,
    *,
    tx_type: TransactionType | None = None,
    payment_method_override: PaymentMethod | None = None,
    occurred_at_override: datetime | None = None,
) -> TransactionOperationDraft:
    normalized = _normalize_for_match(fragment)
    payment_method = _detect_payment_method(normalized)
    if payment_method_override is not None and payment_method_override != PaymentMethod.UNKNOWN:
        # Moyen de paiement annoncé une seule fois pour tout le message
        # (« vendu 2 sacs à 1500 chacun, transport 500 cash »).
        payment_method = payment_method_override
    tx_type = tx_type or _detect_transaction_type(normalized, payment_method)
    if tx_type is None:
        # Ne jamais transformer un montant isolé en dépense par défaut.
        raise ValueError("operation_type_required")
    # Refine sale type once clarification is not needed by explicit method.
    # Ne requalifier en vente que si l'opération est déjà une vente : un apport,
    # une dépense, un achat de stock ou un remboursement ne sont jamais rendus
    # en vente simplement parce qu'un mot comme « reçu » est présent.
    if (
        tx_type in {TransactionType.CASH_SALE, TransactionType.MOBILE_MONEY_SALE}
        and _looks_like_sale(normalized)
        and not _looks_like_credit_sale(normalized)
    ):
        if payment_method == PaymentMethod.MOBILE_MONEY:
            tx_type = TransactionType.MOBILE_MONEY_SALE
        elif payment_method == PaymentMethod.CASH:
            tx_type = TransactionType.CASH_SALE
        else:
            tx_type = TransactionType.CASH_SALE  # placeholder; clarification will be required
    source_account = None
    destination_account = None
    if tx_type == TransactionType.INTERNAL_TRANSFER:
        payment_method = PaymentMethod.UNKNOWN
        source_account, destination_account = _detect_transfer_accounts(normalized)
    needs_clarification, question = _needs_clarification_for_type(normalized, tx_type, payment_method, amount)
    category = _detect_category(normalized, tx_type)
    occurred_at, date_error = _detect_occurred_at(normalized, now)
    if occurred_at_override is not None and not _has_explicit_date(normalized):
        # « Hier j'ai vendu…, payé…, Koffi m'a remis… » : la date en tête de
        # message vaut pour toutes les opérations qui n'en portent pas.
        occurred_at = occurred_at_override
    if date_error:
        needs_clarification = True
        question = date_error
    customer_name = _detect_customer_name(fragment, tx_type)
    supplier_name = _detect_supplier_name(fragment) if tx_type in {TransactionType.SUPPLIER_PAYMENT, TransactionType.STOCK_PURCHASE} else None
    description = fragment.strip()
    return TransactionOperationDraft(
        operation_index=index,
        transaction_type=tx_type,
        amount=amount,
        currency="XOF",
        category=category,
        payment_method=payment_method,
        description=description[:500],
        occurred_at=occurred_at,
        customer_name=customer_name,
        supplier_name=supplier_name,
        counterparty_name=customer_name or supplier_name,
        account_name=None,
        source_account=source_account,
        destination_account=destination_account,
        related_note=None,
        confidence=0.9 if not needs_clarification else 0.6,
        needs_clarification=needs_clarification,
        clarification_question=question,
        raw_excerpt=fragment.strip()[:500],
    )


_SALE_REMAINING_RE = re.compile(
    r"\b(?:vendu|vends|vente)\b[^.!?]*\b(?:doit|doivent|reste)\b", re.IGNORECASE
)


def _format_fcfa(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def _explain_sale_with_remaining_amount(text: str) -> str | None:
    """Reformule une vente dont une partie reste due, au lieu d'une demande vague.

    « J'ai vendu 30 000, le client me doit encore 10 000 » contient deux montants
    et un client implicite : le message ne peut pas être enregistré tel quel,
    mais l'assistant doit montrer qu'il a compris l'opération et indiquer
    exactement ce qui manque (le produit vendu) au lieu de tout faire répéter.
    """

    normalized = _normalize_for_match(text)
    if not _SALE_REMAINING_RE.search(normalized):
        return None
    amounts = _extract_amounts(text)
    if len(amounts) != 2:
        return None
    total = amounts[0].amount
    due = amounts[1].amount
    if not 0 < due < total:
        return None
    paid = total - due
    return (
        f"J'ai compris une vente de {_format_fcfa(total)} FCFA dont "
        f"{_format_fcfa(due)} FCFA restent dus ({_format_fcfa(paid)} FCFA encaissés). "
        f"Pour l'enregistrer, indique le produit vendu et le client, par exemple : "
        f"« J'ai vendu 1 sac de riz à {_format_fcfa(total)}, le client Kossi doit "
        f"{_format_fcfa(due)} »."
    )


class DeterministicTransactionExtractor:
    """Rule-based extractor for common merchant messages in French."""

    def __init__(self, default_timezone: str = "Africa/Lome") -> None:
        self.default_timezone = default_timezone

    def extract(self, text: str, *, now: datetime | None = None) -> ExtractionResult:
        original = (text or "").strip()
        if not original:
            return ExtractionResult(
                success=False,
                needs_clarification=True,
                clarification_question="Quel opération veux-tu enregistrer ? Indique le type, le montant en FCFA et le moyen de paiement.",
                errors=["empty_message"],
                original_text=original,
            )
        # Un montant négatif n'est jamais transformé silencieusement en montant
        # positif : l'opération doit être reformulée explicitement.
        if has_negative_amount(original):
            return ExtractionResult(
                success=False,
                needs_clarification=True,
                clarification_question="Le montant doit être positif. Reformule l'opération avec un montant exact en FCFA.",
                errors=["invalid_amount"],
                original_text=original,
            )
        # Un achat « à crédit » ne permet pas de deviner si l'on crée une
        # dette client ou une achat fournisseur. Cette direction doit être
        # précisée avant toute création d'opération.
        if _looks_like_ambiguous_credit_direction(original):
            return ExtractionResult(
                success=False,
                needs_clarification=True,
                clarification_question=(
                    "À crédit signifie achat fournisseur ou vente client à crédit ? "
                    "Précise aussi le montant, le paiement et le client ou fournisseur."
                ),
                errors=["ambiguous_credit_direction"],
                original_text=original,
            )
        # « Le client n'a payé que 15 000 » n'est pas une dépense de la
        # boutique. Sans référence à une dette, la direction (remboursement
        # de crédit ou paiement partiel d'une vente) doit être précisée.
        if looks_like_client_partial_payment(original, allow_debt_reference=False):
            return ExtractionResult(
                success=False,
                needs_clarification=True,
                clarification_question=(
                    "Le client n'a payé qu'une partie. S'agit-il d'un remboursement "
                    "de crédit ou du paiement partiel d'une vente ? Précise le nom "
                    "du client et le montant total de la vente."
                ),
                errors=["ambiguous_client_payment"],
                original_text=original,
            )
        if looks_like_ambiguous_incoming_payment(original):
            return ExtractionResult(
                success=False,
                needs_clarification=True,
                clarification_question=(
                    "Un montant a été reçu ou payé, mais l'origine n'est pas "
                    "explicite. S'agit-il d'une vente, d'un remboursement de "
                    "crédit, d'un paiement partiel d'une vente, d'un autre "
                    "encaissement, ou d'un paiement sortant ? Précise le client "
                    "et le contexte."
                ),
                errors=["ambiguous_payment_direction"],
                original_text=original,
            )
        if _REMAINING_PAYMENT_RE.search(_normalize_for_match(original)):
            return ExtractionResult(
                success=False,
                needs_clarification=True,
                clarification_question=(
                    "Un reste dû est mentionné, mais pas son sens. Le reste "
                    "est-il dû par le client, dû par la boutique, déjà payé, "
                    "ou seulement un paiement futur ? Précise le client, le "
                    "montant total et ce qui a déjà été payé."
                ),
                errors=["ambiguous_remaining_payment"],
                original_text=original,
            )

        # Les notes vocales contiennent souvent des répétitions (« j'ai j'ai payé »).
        # On les réduit avant toute extraction pour éviter les faux montants.
        working = _collapse_repeated_words(original)

        tz = ZoneInfo(self.default_timezone)
        now_dt = now.astimezone(tz) if now else datetime.now(tz)
        normalized = _normalize_for_match(working)

        # Ignore obvious non-financial questions/greetings.
        if _contains_any(normalized, ["bonjour", "salut", "bonsoir", "merci", "comment ca va"]) and not _extract_amounts(original):
            return ExtractionResult(success=False, needs_clarification=False, errors=["non_financial_message"], original_text=original)

        fragments = _split_operations(working)
        # Une seule somme pour plusieurs fragments (« ... et le tout me fait X »)
        # décrit une seule opération : on ne doit pas la décomposer.
        if len(fragments) > 1 and len(_extract_amounts(working)) == 1:
            fragments = [working]
        # Contexte temporel porté par le message entier (« Hier j'ai vendu…,
        # payé…, Koffi m'a remis… »). Il ne s'applique qu'aux fragments sans
        # date propre ; une date explicite dans un fragment reste prioritaire.
        whole_occurred_at, whole_date_error = _detect_occurred_at(normalized, now_dt)
        shared_occurred_at = None if whole_date_error else whole_occurred_at
        operations: list[TransactionOperationDraft] = []
        errors: list[str] = []
        questions: list[str] = []
        blocking_errors: set[str] = set()

        whole_payment = _detect_payment_method(normalized)
        # REG-M4 (suite) : une réponse de clarification fusionnée en fin de
        # message (« Précision: dépense » / « Précision: achat de stock »)
        # se rattache syntaxiquement à la dernière jambe, pas à l'achat
        # ambigu. Sans propagation, la question de nature se repose en
        # boucle. On résout la nature depuis cette précision explicite.
        nature_precision: TransactionType | None = None
        _prec = re.search(r"precision[^a-z0-9]{0,3}([a-z ]*)", normalized)
        if _prec:
            _tail = _prec.group(1)
            _has_depense = "depense" in _tail
            _has_stock = "stock" in _tail
            if _has_depense and not _has_stock:
                nature_precision = TransactionType.EXPENSE
            elif _has_stock and not _has_depense:
                nature_precision = TransactionType.STOCK_PURCHASE
        for idx, fragment in enumerate(fragments, start=1):
            amounts = _extract_amounts(fragment)
            normalized_fragment = _normalize_for_match(fragment)
            fragment_payment = _detect_payment_method(normalized_fragment)
            tx_type = _detect_transaction_type(normalized_fragment, fragment_payment)
            if not amounts:
                # If fragment looks financial but amount missing.
                if tx_type is not None:
                    questions.append("Quel est le montant exact en FCFA de l'opération ?")
                    errors.append("missing_amount")
                    blocking_errors.add("missing_amount")
                continue
            if len(amounts) > 1:
                # Achat de stock avec total étiqueté (« à 4000, total 40000 ») :
                # pas d'ambiguïté, le montant est résolu par _stock_purchase_total.
                if not (
                    tx_type == TransactionType.STOCK_PURCHASE
                    and _labeled_stock_total(normalized_fragment) is not None
                ):
                    # Ambiguous: multiple amounts in one fragment.
                    questions.append("J'ai détecté plusieurs montants dans la même opération. Peux-tu préciser le montant exact à enregistrer ?")
                    errors.append("ambiguous_amounts")
                    blocking_errors.add("ambiguous_amounts")
                    continue
            if tx_type is None:
                # Un montant seul (ou accompagné uniquement d'un moyen de
                # paiement) ne suffit pas à déterminer une opération. Ne jamais
                # le transformer en dépense par défaut.
                questions.append(
                    "J'ai détecté un montant sans type d'opération. "
                    "Précise s'il s'agit d'une vente, d'une dépense, d'un crédit, "
                    "d'un remboursement ou d'un transfert."
                )
                errors.append("missing_operation_type")
                blocking_errors.add("missing_operation_type")
                continue
            amount = amounts[0].amount
            if tx_type == TransactionType.STOCK_PURCHASE:
                amount = _stock_purchase_total(normalized_fragment, amount)
            if tx_type in {TransactionType.CASH_SALE, TransactionType.MOBILE_MONEY_SALE}:
                amount = _generic_sale_total(fragment, amount)
            op = _build_operation(
                fragment,
                amount,
                idx,
                now_dt,
                tx_type=tx_type,
                payment_method_override=(
                    whole_payment if fragment_payment == PaymentMethod.UNKNOWN else None
                ),
                occurred_at_override=shared_occurred_at,
            )
            if (
                nature_precision is not None
                and op.needs_clarification
                and op.clarification_question
                and "nature de cet achat" in op.clarification_question
            ):
                op.transaction_type = nature_precision
                op.needs_clarification = False
                op.clarification_question = None
            operations.append(op)
            if op.needs_clarification and op.clarification_question:
                questions.append(op.clarification_question)

        # Une ambiguïté structurelle invalide tout le message : mieux vaut
        # demander une reformulation que créer une opération partielle ou
        # fusionner ensuite la réponse avec le mauvais fragment.
        if blocking_errors:
            guided = _explain_sale_with_remaining_amount(working)
            if guided:
                blocking_question = guided
            elif "ambiguous_amounts" in blocking_errors or len(fragments) > 1:
                blocking_question = (
                    "J'ai détecté plusieurs montants ou plusieurs opérations ambiguës. "
                    "Reformule chaque opération avec son type et son montant, par exemple : "
                    "« vente 5000 cash ; dépense 3000 transport cash »."
                )
            else:
                blocking_question = questions[0]
            return ExtractionResult(
                success=False,
                operations=[],
                needs_clarification=True,
                clarification_question=blocking_question,
                errors=errors,
                original_text=original,
            )

        if not operations:
            if questions:
                return ExtractionResult(
                    success=False,
                    needs_clarification=True,
                    clarification_question=questions[0],
                    errors=errors or ["unable_to_extract"],
                    original_text=original,
                )
            return ExtractionResult(
                success=False,
                needs_clarification=False,
                errors=["unable_to_extract"],
                original_text=original,
            )

        # Re-index operations sequentially.
        for i, op in enumerate(operations, start=1):
            op.operation_index = i

        needs_clarification = any(op.needs_clarification for op in operations) or bool(errors)
        clarification_question = questions[0] if questions else None
        if needs_clarification and not clarification_question:
            clarification_question = "Peux-tu préciser les informations manquantes pour que je puisse préparer l'aperçu ?"

        return ExtractionResult(
            success=not needs_clarification,
            operations=operations,
            needs_clarification=needs_clarification,
            clarification_question=clarification_question,
            errors=errors,
            original_text=original,
        )


_default_extractor: TransactionExtractor | None = None


def get_transaction_extractor(default_timezone: str = "Africa/Lome") -> TransactionExtractor:
    global _default_extractor
    if _default_extractor is None or getattr(_default_extractor, "default_timezone", None) != default_timezone:
        _default_extractor = DeterministicTransactionExtractor(default_timezone=default_timezone)
    return _default_extractor
