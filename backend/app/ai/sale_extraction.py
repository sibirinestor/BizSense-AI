"""Sale comprehension layer (provider-agnostic).

The AI layer only *understands* a merchant message and returns a validated
structure. It never computes definitive totals, never touches the database and
never decides to record a sale: the business layer does all of that after an
explicit confirmation.

Two providers are available:
- ``simulated``: deterministic French parser, no network call, used by the test
  suite and as the default MVP provider.
- ``openai``: chat-completions compatible provider configured through
  environment variables. Its JSON output is validated with Pydantic before it
  reaches the business services.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Protocol

import httpx

from app.schemas.sale_extraction import ExtractedSaleLine, SaleExtractionDraft
from app.services.ai_gateway import gateway as _ai_gateway
from app.services.french_numbers import (
    first_amount as first_french_amount,
    parse_french_number,
    parse_leading_french_number,
)
from app.services.ai_gateway.errors import (
    AIGatewayError,
    AIRequestRejected,
)

logger = logging.getLogger(__name__)


class SaleExtractionError(RuntimeError):
    """Base class for controlled AI-layer failures."""


class SaleExtractionUnavailable(SaleExtractionError):
    """The provider is not configured or is temporarily unreachable."""


class SaleExtractionInvalidResponse(SaleExtractionError):
    """The provider answered with something that is not a valid sale draft."""


class SaleExtractionProvider(Protocol):
    name: str

    async def extract_sale(self, text: str, *, now: datetime | None = None) -> SaleExtractionDraft: ...


# ---------------------------------------------------------------------------
# Deterministic French parsing helpers (also used by the simulated provider)
# ---------------------------------------------------------------------------

_APOSTROPHES = "'’`"
_QTY_WORDS: dict[str, Decimal] = {
    "un": Decimal("1"),
    "une": Decimal("1"),
    "deux": Decimal("2"),
    "trois": Decimal("3"),
    "quatre": Decimal("4"),
    "cinq": Decimal("5"),
    "six": Decimal("6"),
    "sept": Decimal("7"),
    "huit": Decimal("8"),
    "neuf": Decimal("9"),
    "dix": Decimal("10"),
    "onze": Decimal("11"),
    "douze": Decimal("12"),
    "quinze": Decimal("15"),
    "vingt": Decimal("20"),
    "demi": Decimal("0.5"),
}

# Measure word -> (canonical unit, is_measure)
_MEASURES: dict[str, str] = {
    "sac": "sac",
    "sacs": "sac",
    "bidon": "bidon",
    "bidons": "bidon",
    "kilo": "kg",
    "kilos": "kg",
    "kg": "kg",
    "sachet": "sachet",
    "sachets": "sachet",
    "carton": "carton",
    "cartons": "carton",
    "bouteille": "bouteille",
    "bouteilles": "bouteille",
    "paquet": "paquet",
    "paquets": "paquet",
    "litre": "litre",
    "litres": "litre",
    "piece": "pièce",
    "pieces": "pièce",
    "boite": "boîte",
    "boites": "boîte",
    "tasse": "tasse",
    "tasses": "tasse",
    "savon": "savon",
    "savons": "savon",
    "pain": "pain",
    "pains": "pain",
    "casier": "casier",
    "casiers": "casier",
    "caisse": "caisse",
    "caisses": "caisse",
}

# Queue d'échelle accolée à un montant : « k » (« 2,5k »), « m » seul
# (« 1m », ambigu — consommé pour être rejeté par ``_parse_amount``), ou
# mot d'échelle (« 1,5 million », « 30 mille »), éventuellement suivie d'un
# second tronçon chiffré (« 1 million 500 mille »). Sans cette queue, les
# regex de prix ne capturaient que « 1,5 » ou « 30 » et lisaient 15 / 30.
_SCALE_WORD = r"(?:millions?|milliards?|mille|milliers?)"
_AMOUNT_TAIL = (
    rf"(?:\s*(?:k(?![a-zà-ÿ0-9])|{_SCALE_WORD}\b|m(?![a-zà-ÿ0-9]))"
    rf"|\s+{_SCALE_WORD}\b(?:\s+(?:et\s+)?\d[\d \u00a0.,]*)?)*"
)
_AMOUNT_RE = re.compile(
    rf"(?<!\d)(\d{{1,3}}(?:[ \u00a0.,]\d{{3}})+|\d+(?:[.,]\d+)?{_AMOUNT_TAIL})"
    r"(?:\s*(?:fcfa|f\s*cfa|cfa|francs?|xof|f))?(?!\d)",
    re.IGNORECASE,
)
_PREFIX_RE = re.compile(
    r"^(?:j[\'’]?ai\s+vendu|jai\s+vendu|j\s+ai\s+vendu|j[\'’]?ai\s+fait\s+une\s+vente\s+de|"
    r"une\s+vente\s+de|vente\s+de|vendu|vends|vdu|je\s+viens\s+de\s+vendre|vendre)\s+",
    re.IGNORECASE,
)
# Pattern court des commerçants : « 3 sacs de riz 1500 cash » — montant nu en
# fin de ligne, lu comme prix unitaire (ambigu : à confirmer dans l'aperçu).
_SHORTHAND_PRICE_SUFFIX_RE = re.compile(
    rf"\s+(?P<amount>\d[\d \u00a0.,]*{_AMOUNT_TAIL})(?:\s*(?:fcfa|f\s*cfa|cfa|francs?|xof|f))?"
    r"(?:\s+(?:cash|momo|flooz|t-?money|especes?|mobile\s+money))?\s*$",
    re.IGNORECASE,
)
_PARTITIVE_RE = re.compile(r"^(?:du|de\s+la|de\s+l[\'’]?|des|le|la|les)\s+(.+)$", re.IGNORECASE)
_QTY_AT_START_RE = re.compile(
    r"^(\d+(?:[.,]\d+)?|" + "|".join(_QTY_WORDS) + r")\b\s+(.+)$", re.IGNORECASE
)
_PRICE_SUFFIX_RE = re.compile(
    rf"\s+(?:a|à)\s+(\d[\d \u00a0.,]*{_AMOUNT_TAIL})(?:\s*(?:fcfa|f\s*cfa|cfa|francs?|xof|f))?.*$",
    re.IGNORECASE,
)
# Total explicite de la ligne : « pour 8 000 », « 8 000 au total ».
_PAYMENT_SUFFIX = r"(?:\s+(?:cash|momo|flooz|t-?money|especes?|mobile\s+money))?"
_TOTAL_SUFFIX_RE = re.compile(
    r"\s+(?:pour|au\s+total|en\s+tout|total)\s+"
    rf"(?P<amount>\d[\d \u00a0.,]*{_AMOUNT_TAIL})(?:\s*(?:fcfa|f\s*cfa|cfa|francs?|xof|f))?"
    + _PAYMENT_SUFFIX
    + r"\s*[.!?]*\s*$",
    re.IGNORECASE,
)
_TOTAL_AFTER_RE = re.compile(
    rf"\s+(?P<amount>\d[\d \u00a0.,]*{_AMOUNT_TAIL})(?:\s*(?:fcfa|f\s*cfa|cfa|francs?|xof|f))?"
    r"\s+(?:au\s+total|en\s+tout)"
    + _PAYMENT_SUFFIX
    + r"\s*[.!?]*\s*$",
    re.IGNORECASE,
)
# « à 8 000 chacun / le paquet / par sac » lève l'ambiguïté unitaire.
_UNIT_PRICE_QUALIFIER_RE = re.compile(
    r"\b(?:chacun|chacune|chaque|unite|par\s+[a-z]+|"
    r"l['’]?unite|le\s+(?:sac|paquet|bidon|carton|kilo|litre|bouteille|piece)|la\s+piece)\b",
    re.IGNORECASE,
)
_WORD_PRICE_SUFFIX_RE = re.compile(r"\s+(?:a|à)\s+(?P<price>.+)$", re.IGNORECASE)
_CLIENT_PURCHASE_PREFIX_RE = re.compile(
    r"^(?:(?:un|une|le|la)\s+)?client\s+(?:[a-z][a-z'\-]+\s+){0,2}"
    r"(?:vient\s+de\s+prendre|a\s+pris|prend|a\s+achete|achete|a\s+paye|paye)\s+"
    r"|^(?:il|elle)\s+(?:a\s+)?(?:pris|achete|paye)\s+",
    re.IGNORECASE,
)
_SALE_HINT_RE = re.compile(
    r"\b(?:vendu|vends|vdu|vente|vendre|encaisse|encaissement)\b", re.IGNORECASE
)
_CLIENT_PURCHASE_HINT_RE = re.compile(
    r"\bclient\b.*\b(?:prend|prendre|pris|achete|paye)\b|\ba\s+credit\b",
    re.IGNORECASE,
)
_CUSTOMER_PATTERNS = (
    re.compile(
        r"\bclient\s+(?!(?:vient|a|prend|achete|paye|paie|m|me|nous|qui|est)\b)"
        r"([a-z][a-z'\-]+(?:\s+[a-z][a-z'\-]+){0,2})",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:a\s+credit|credit|dette)\s+(?:pour|a|au|chez)\s+([a-z][a-z'\-]+(?:\s+[a-z][a-z'\-]+){0,2})",
        re.IGNORECASE,
    ),
    re.compile(r"\bpour\s+([a-z][a-z'\-]+(?:\s+[a-z][a-z'\-]+){0,2})\s*$", re.IGNORECASE),
    re.compile(r"\bs['’]?appelle\s+([a-z][a-z'\-]+(?:\s+[a-z][a-z'\-]+){0,2})", re.IGNORECASE),
    re.compile(r"\bnomm[ée]e?\s+([a-z][a-z'\-]+(?:\s+[a-z][a-z'\-]+){0,2})", re.IGNORECASE),
)
_NAME_STOPWORDS = {
    "a",
    "au",
    "aux",
    "avec",
    "cash",
    "cette",
    "ce",
    "credit",
    "dette",
    # Verbes et adverbes qui suivent le nom du client (« le client Kossi doit
    # encore 4 000 ») et ne doivent jamais entrer dans son nom.
    "devra",
    "devrait",
    "doit",
    "doivent",
    "encore",
    "regle",
    "reglee",
    "du",
    "de",
    "des",
    "en",
    "espece",
    "especes",
    "est",
    "et",
    "la",
    "le",
    "les",
    "liquide",
    "me",
    "moi",
    "momo",
    "money",
    "mobile",
    "nous",
    "paie",
    "paye",
    "pour",
    "qui",
    "reste",
    "sur",
    "un",
    "une",
    "vente",
    "verse",
}
_PAYMENT_CASH = ("cash", "espece", "especes", "liquide", "caisse", "comptant")
_PAYMENT_MOBILE = ("momo", "mobile money", "flooz", "tmoney", "t-money", "wave", "orange money", "mix by yas")
_CREDIT_WORDS = ("a credit", "au credit", "credit", "dette", "me doit")


def normalize_text(value: str | None) -> str:
    text = (value or "").strip().lower()
    for ch in _APOSTROPHES:
        text = text.replace(ch, "'")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\s+", " ", text)
    return text


def price_basis_is_ambiguous(
    *,
    raw_excerpt: str | None,
    quantity: Decimal | None,
    unit_price: int | None,
    line_total: int | None,
) -> bool:
    """Vrai si un prix unitaire a été déduit sans que le commerçant ait dit
    s'il s'agissait du prix de chaque unité ou du total de la ligne."""

    if line_total is not None or unit_price is None or quantity is None:
        return False
    if Decimal(quantity) <= 1:
        return False
    return not bool(_UNIT_PRICE_QUALIFIER_RE.search(normalize_text(raw_excerpt or "")))


def _normalize_name_token(token: str) -> str:
    token = token.strip(" .,!?:;()[]")
    if len(token) > 3 and token.endswith("s"):
        return token[:-1]
    return token


# ---------------------------------------------------------------------------
# Parseur canonique de montant (REG-C1, voie vente)
# ---------------------------------------------------------------------------
# Sémantique alignée sur la voie générique (``transaction_extraction`` +
# ``french_numbers``) quand elle est sûre, plus stricte sinon : zéro
# montant silencieusement faux. Toute forme non validée vaut ``None``
# (clarification). En particulier :
# - groupes de milliers : « 25 500 », « 25.500 », « 1,500 », « 1.500.000 » ;
# - décimale (virgule/point) seulement multipliée par « k » ou une échelle,
#   avec résultat entier exact (« 2,5k », « 1,5 million », « 2,5 mille ») ;
# - décimale nue (« 30000,5 », « 1,5 ») -> ``None`` : jamais recollée
#   en « 300005 » / « 15 » comme l'ancien parseur ;
# - forme « milliers » suivie de « k »/échelle (« 1,500k ») -> ``None`` ;
# - « 1m » (suffixe « m » seul) -> ``None`` ;
# - séparateurs mixtes / groupes irréguliers -> ``None``.

_THOUSANDS_SPACE_RE = re.compile(r"^\d{1,3}(?: \d{3})+$")
_THOUSANDS_SEP_RE = re.compile(r"^\d{1,3}([.,])\d{3}(?:\1\d{3})*$")
_DECIMAL_CORE_RE = re.compile(r"^\d+[.,]\d+$")
_PLAIN_INT_RE = re.compile(r"^\d+$")
_CURRENCY_TAIL_RE = re.compile(r"(?:\s*(?:fcfa|f\s*cfa|cfa|francs?|xof|f))+\s*$")
_SINGLE_M_RE = re.compile(r"^\d+(?:[.,]\d+)?\s*m$")
_SCALE_FACTORS = {
    "mille": 1000,
    "millier": 1000,
    "milliers": 1000,
    "million": 1000000,
    "millions": 1000000,
    "milliard": 1000000000,
    "milliards": 1000000000,
}
_SCALE_GROUPS = {
    "mille": "mille",
    "millier": "mille",
    "milliers": "mille",
    "million": "million",
    "millions": "million",
    "milliard": "milliard",
    "milliards": "milliard",
}


def _pure_digit_value(text: str) -> int | None:
    """Entier ou groupes de milliers uniquement ; décimale nue -> ``None``."""

    if _PLAIN_INT_RE.match(text):
        value = int(text)
    elif _THOUSANDS_SPACE_RE.match(text):
        value = int(text.replace(" ", ""))
    elif _THOUSANDS_SEP_RE.match(text):
        value = int(re.sub(r"[.,]", "", text))
    else:
        return None
    return value if value > 0 else None


def _scaled_decimal_value(core: str, multiplier: int) -> int | None:
    """``core`` (plain, décimal ou milliers par espaces) × ``multiplier``.

    Exige un entier exact. La forme « milliers » à virgule/point (« 1,500 »)
    est exclue : multiplier une décimale (« 1,5k ») ou des milliers
    (« 1500k ») est ambigu, on clarifie au lieu de deviner.
    """

    if _THOUSANDS_SEP_RE.match(core):
        return None
    if _THOUSANDS_SPACE_RE.match(core):
        value = Decimal(int(core.replace(" ", ""))) * multiplier
    elif _PLAIN_INT_RE.match(core):
        value = Decimal(int(core)) * multiplier
    elif _DECIMAL_CORE_RE.match(core):
        value = Decimal(core.replace(",", ".")) * multiplier
    else:
        return None
    if value <= 0 or value != value.to_integral_value():
        return None
    return int(value)


def _parse_mixed_amount(text: str) -> int | None:
    """Montant mêlant chiffres et échelles (« 1,5 million », « 30 mille »)."""

    m_single = re.fullmatch(
        r"(?P<core>.+?)\s+(?P<scale>millions?|milliards?|mille|milliers?)", text
    )
    if m_single and not any(
        token in _SCALE_FACTORS for token in m_single.group("core").split()
    ):
        factor = _SCALE_FACTORS[m_single.group("scale")]
        core = m_single.group("core").strip()
        if re.fullmatch(r"[\d \t.,]+", core):
            return _scaled_decimal_value(core, factor)
        word_value = parse_french_number(core)
        if word_value is not None:
            return word_value * factor if word_value > 0 else None

    # Délégation à french_numbers (rejette échelles répétées, inconnus et
    # résultats non entiers), après garde-fous sur les jetons numériques :
    # un jeton « 1,500 » y vaudrait 1,5 et deux jetons chiffrés adjacents
    # (« 1 500 mille » hors cas simple ci-dessus) y seraient additionnés.
    tokens = text.split()
    numeric = [bool(re.fullmatch(r"\d+(?:[.,]\d+)?", token)) for token in tokens]
    if any(flag and _THOUSANDS_SEP_RE.match(token) for flag, token in zip(numeric, tokens)):
        return None
    if any(left and right for left, right in zip(numeric, numeric[1:])):
        return None
    return parse_french_number(text)


def _parse_amount(raw: str) -> int | None:
    """Lecture canonique d'un montant de la voie vente (voir bloc ci-dessus)."""

    text = normalize_text(raw or "").strip().rstrip(" .,!?:;").strip()
    while True:
        stripped = _CURRENCY_TAIL_RE.sub("", text).strip()
        if stripped == text:
            break
        text = stripped
    if not text:
        return None
    # « 1m » / « 1 m » : suffixe « m » seul, jamais converti en silence.
    if _SINGLE_M_RE.match(text):
        return None
    # Suffixe « k » des commerçants : « 5k » = 5 000, « 2,5k » = 2 500.
    if text.endswith("k"):
        return _scaled_decimal_value(text[:-1].strip(), 1000)
    if not any(ch.isdigit() for ch in text):
        # En toutes lettres (« quinze mille », « un million ») ou invalide
        # (« mille mille ») : french_numbers tranche, sans deviner.
        return parse_french_number(text)
    if any(ch.isalpha() for ch in text):
        return _parse_mixed_amount(text)
    return _pure_digit_value(text)


def _has_repeated_scale(tail: str) -> bool:
    """Vrai si la queue contient deux échelles du même groupe (« mille mille »)."""

    tokens = [
        token.strip(".,!?:;")
        for token in normalize_text(tail).split()
        if token and token != "et"
    ]
    return any(
        _SCALE_GROUPS.get(left) is not None and _SCALE_GROUPS[left] == _SCALE_GROUPS.get(right)
        for left, right in zip(tokens, tokens[1:])
    )


def _parse_quantity(token: str) -> Decimal | None:
    lowered = token.strip().lower()
    if lowered in _QTY_WORDS:
        return _QTY_WORDS[lowered]
    try:
        value = Decimal(lowered.replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return value if value > 0 else None


def _split_clauses(text: str) -> list[str]:
    # Keep decimal commas ("1,5 kg") and thousands dots ("25.500") inside
    # their clause instead of splitting the amount in two.
    protected = re.sub(r"(?<=\d),(?=\d)", "\x01", text)
    protected = re.sub(r"(?<=\d)\.(?=\d)", "\x02", protected)
    parts = re.split(r"[.;\n]|\s*,\s*|\s+et\s+|\s+puis\s+|\s+ensuite\s+", protected, flags=re.IGNORECASE)
    return [
        p.replace("\x01", ",").replace("\x02", ".").strip(" .,!?:;")
        for p in parts
        if p.strip(" .,!?:;")
    ]


def _clean_product_text(value: str) -> str:
    cleaned = re.sub(r"\b(?:fcfa|f\s*cfa|cfa|francs?|xof)\b", " ", value, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,!?:;-")
    return cleaned


def parse_product_phrase(raw_clause: str) -> ExtractedSaleLine | None:
    """Parse one clause such as ``deux sacs de riz à 18 000 FCFA``.

    Returns ``None`` when the clause is not a product line (payment, greeting,
    customer clause...). Quantity and price are optional: the conversation layer
    will ask for whatever is missing.
    """

    clause = normalize_text(raw_clause)
    if not clause:
        return None
    # Adverbe temporel en tête (« hier j'ai vendu… ») : consommé ici, la date
    # explicite est résolue séparément (explicit_dates_from_text).
    clause = re.sub(
        r"^(?:avant[- ]hier|hier|aujourd'hui|aujourd’hui|demain|ce jour)\s+",
        "",
        clause,
    ).strip()
    clause = _PREFIX_RE.sub("", clause).strip()
    clause = _CLIENT_PURCHASE_PREFIX_RE.sub("", clause).strip()
    if not clause:
        return None

    quantity: Decimal | None = None
    remainder = clause
    m_qty = _QTY_AT_START_RE.match(clause)
    if m_qty:
        quantity = _parse_quantity(m_qty.group(1))
        remainder = m_qty.group(2).strip()
    elif m_attached := re.match(r"^(\d+(?:[.,]\d+)?)([a-zà-ÿ].*)$", clause):
        # Quantité accolée au produit (« 4sacs de riz … »), fréquente à l'oral
        # tapé vite : le chiffre reste une quantité, le reste est le produit.
        quantity = _parse_quantity(m_attached.group(1))
        remainder = m_attached.group(2).strip()
    else:
        m_partitive = _PARTITIVE_RE.match(clause)
        if m_partitive:
            remainder = m_partitive.group(1).strip()
        else:
            return None

    if not remainder:
        return None

    unit = "pièce"
    first, _, rest = remainder.partition(" ")
    measure = _MEASURES.get(first.strip(".,"))
    if measure and rest and not re.match(r"^(?:a|à)\s+", rest.strip()):
        unit = measure
        remainder = rest.strip()
        remainder = re.sub(r"^(?:de\s+|d')", "", remainder).strip()
    elif measure:
        # « deux savons à 500 » : le mot de mesure est aussi le produit.
        unit = "pièce"
        # On conserve le prix éventuel dans ``remainder`` pour le retirer plus bas.
        if not rest:
            remainder = first.strip(".,")

    if not remainder:
        return None

    # "à crédit" is a payment fact, not part of the product name.
    remainder = re.sub(r"\s+(?:a|au)\s+credit\b.*$", "", remainder).strip()

    documented_price: int | None = None
    documented_total: int | None = None
    # Un total explicite (« pour 8 000 », « 8 000 au total ») ne doit jamais
    # être confondu avec un prix unitaire.
    m_total = _TOTAL_SUFFIX_RE.search(remainder) or _TOTAL_AFTER_RE.search(remainder)
    if m_total:
        documented_total = _parse_amount(m_total.group("amount"))
        remainder = remainder[: m_total.start()].strip()
    # Le prix par unité peut être explicite à la fois (« 2 sacs à 18 000
    # pour 36 000 ») : extraire le prix sans perdre le total de ligne. Le
    # total reste la source retenue par `_resolve_line_total_hint`.
    m_price = _PRICE_SUFFIX_RE.search(remainder)
    if m_price:
        documented_price = _parse_amount(m_price.group(1))
        remainder = remainder[: m_price.start()].strip()
    elif documented_total is None:
        if quantity is not None and (
            m_short := _SHORTHAND_PRICE_SUFFIX_RE.search(remainder)
        ):
            documented_price = _parse_amount(m_short.group("amount"))
            remainder = remainder[: m_short.start()].strip()
        else:
            # « trois sacs de riz à cinq mille chacun » : le prix peut être dicté
            # en lettres. On ne consomme la queue que si elle contient un montant.
            m_word_price = _WORD_PRICE_SUFFIX_RE.search(remainder)
            if m_word_price:
                word_price = parse_leading_french_number(m_word_price.group("price"))
                # Une échelle répétée (« mille mille ») est un prix tenté
                # mais invalide : on consomme la queue (produit propre) avec
                # un prix ``None`` — clarification, jamais de devinette.
                if word_price is not None or _has_repeated_scale(
                    m_word_price.group("price")
                ):
                    documented_price = word_price
                    remainder = remainder[: m_word_price.start()].strip()

    # « l'unité est à 4000 » a déjà servi de prix : ne pas le garder dans le nom.
    remainder = re.sub(r"\s+(?:l'unite|unite)\s+(?:est\s*)?$", "", remainder).strip()
    remainder = re.sub(r"\s+est$", "", remainder).strip()

    product_text = _clean_product_text(remainder)
    if not product_text or len(product_text) < 2:
        return None
    # Un montant isolé n'est jamais un produit (« vendu 30 000 » produisait
    # la ligne « 000 » avec une quantité 30).
    if not re.search(r"[^\W\d_]", product_text):
        return None
    # Never turn a payment/customer clause into a product line.
    if re.search(
        r"\b(?:client|paye|paie|verse|espece|especes|liquide|cash|comptant|momo|money|credit)\b",
        product_text,
    ):
        return None

    return ExtractedSaleLine(
        product_text=product_text[:200],
        quantity=quantity,
        unit=unit[:32],
        unit_price=documented_price,
        line_total=documented_total,
        price_ambiguous=price_basis_is_ambiguous(
            raw_excerpt=raw_clause,
            quantity=quantity,
            unit_price=documented_price,
            line_total=documented_total,
        ),
        raw_excerpt=raw_clause.strip()[:500],
    )


def _clean_person_name(raw: str) -> str | None:
    words = [w for w in raw.split() if _normalize_name_token(w) not in _NAME_STOPWORDS]
    if not words:
        return None
    return " ".join(w.capitalize() for w in words)


def _detect_payment_method(text: str) -> str:
    if any(token in text for token in _PAYMENT_MOBILE):
        return "mobile_money"
    if any(token in text for token in _PAYMENT_CASH):
        return "cash"
    return "unknown"


# Un paiement annoncé (« payé », « en cash », « en espèces », « réglé par momo »,
# « comptant ») solde la vente : le commerçant encaisse le total. Seuls les mots
# de crédit explicites (dette, doit, acompte, reste à payer…) maintiennent une
# vente à crédit. Sans cette distinction, « vendu un sac à 30 000 en cash » était
# traité comme un crédit de 30 000 et l'assistant réclamait un client à tort.
_SETTLEMENT_SIGNAL_RE = re.compile(
    r"\b(?:paye|payee|payes|payees|paie|paiee|regle|reglee|reglement|verse|versee|remis"
    r"|remise|comptant|tout paye|cash|espece|especes|liquide|encaisse|encaissee"
    r"|momo|mobile money|flooz|tmoney|tmoney|wave|orange money)\b"
)
_CREDIT_SIGNAL_RE = re.compile(
    r"\b(?:a credit|au credit|credit|credit total|dette|doit|doivent|devra|devrait"
    r"|acompte|avance|partiel|partielle|plus tard|reste a payer|reste a regler"
    r"|reporte|tranche)\b"
)


# Montant annoncé comme encore dû : « le client me doit encore 10 000 ».
# La queue d'échelle/« k » est capturée avec le montant pour que le parseur
# canonique le lise (« doit 1,5 million » -> dû 1 500 000 lu, puis la garde
# REG-H3 ci-dessous refuse toujours d'en dériver un encaissé).
_CREDIT_DUE_RE = re.compile(
    r"\b(?:doit|doivent|devra|devrait|reste|restent)\b[^\d]{0,25}"
    r"(\d[\d\s.,\u00a0]*(?:\s*(?:k|millions?|milliards?|mille|milliers?|m(?![a-z0-9])))?)"
)

# REG-C1 (garde minimale, voie vente) : formes que l'ancien parseur de
# vente lisait silencieusement faux (« 1m » → 1, « 1,5 million » → 15).
# Le parseur canonique (``_parse_amount``, lot REG-C1 complet) lit
# désormais correctement les formes « million »/« k » et rejette « 1m » ;
# cette garde, appliquée dans ``message_processor``, est conservée comme
# filet pour le suffixe « m » nu uniquement (voir ci-dessous).
# MEDIUM-2 : le « m » seul n'est ambigu qu'en contexte monétaire — espacé
# (« à 1 m », « à 1,5 m ») il l'est aussi, mais « 3m de satin » (mètres,
# quantité) et « 15h30m » (heure) ne sont pas des montants : les exclure
# évite de détruire un prix correct (« 3m de satin à 5000 » garde 5000).
# Lot 1 : « million(s) » et « k » sont désormais parsés canoniquement
# (1,5 million -> 1 500 000) : plus d'alternative million dans la garde.
# Seul le « m » suffixe nu (1m / 1 m) reste ambigu -> clarification.
_AMBIGUOUS_AMOUNT_RE = re.compile(
    r"(?<![0-9h])\d+(?:[.,]\d+)?\s*m(?!\s+de\b)(?![a-zà-ÿ0-9])",
    re.IGNORECASE,
)


def has_ambiguous_amount_pattern(text: str | None) -> bool:
    """Vrai si le texte contient une forme de montant ambiguë REG-C1."""

    return bool(_AMBIGUOUS_AMOUNT_RE.search(normalize_text(text or "")))


def _credit_due_amount(normalized: str) -> int | None:
    match = _CREDIT_DUE_RE.search(normalized)
    if not match:
        return None
    return _parse_amount(match.group(1))


def _known_lines_total(lines: list[ExtractedSaleLine]) -> int | None:
    """Total provisoire des lignes entièrement chiffrées, sinon None."""
    total = 0
    for line in lines:
        if line.quantity is None:
            return None
        if line.line_total is not None:
            total += line.line_total
            continue
        if line.unit_price is None:
            return None
        total += int(line.quantity * line.unit_price)
    return total


def apply_payment_semantics(text: str, draft: SaleExtractionDraft) -> SaleExtractionDraft:
    """Rend déterministe la lecture du règlement, quel que soit le provider.

    Le LLM peut renvoyer ``paid_in_full=false`` sur « vendu un sac à 30 000 en
    cash ». Cette fonction applique la règle métier au résultat de l'extraction,
    sans jamais inventer de montant :

    - un mot de crédit explicite garde la vente à crédit ;
    - un montant encaissé explicite reste prioritaire et n'est jamais modifié ;
    - un règlement annoncé sans montant partiel solde la vente ;
    - sans aucune indication de paiement, rien n'est supposé.
    """

    if not draft.is_sale or not draft.lines:
        return draft

    normalized = normalize_text(text)
    settled = bool(_SETTLEMENT_SIGNAL_RE.search(normalized))
    on_credit = bool(_CREDIT_SIGNAL_RE.search(normalized))
    detected = _detect_payment_method(normalized)
    if draft.payment_method == "unknown" and detected != "unknown":
        draft.payment_method = detected

    if on_credit:
        # Une vente à crédit n'est jamais soldée par une mention de moyen de
        # paiement : le cash annoncé peut n'être qu'une intention.
        if draft.paid_in_full:
            draft.paid_in_full = False
        if draft.amount_paid is None:
            due = _credit_due_amount(normalized)
            total = _known_lines_total(draft.lines)
            if due is not None and total is not None and 0 < due < total:
                # REG-H3 : ne jamais dériver « encaissé = total − dû » quand
                # la base de prix est ambiguë (« 2 sacs à 15 000, il doit
                # 10 000 » : 15 000 est peut-être le total, pas l'unité) ou
                # quand le dû a été lu dans une forme ambiguë (« 1m »,
                # « 1,5 million »). On laisse amount_paid à None :
                # price_basis/missing-fields déclenchent la clarification,
                # rien n'est inventé. Sans dérivation en jeu (pas de dû
                # exploitable), le comportement existant est inchangé.
                if any(line.price_ambiguous for line in draft.lines) or (
                    has_ambiguous_amount_pattern(normalized)
                ):
                    return draft
                # « vendu 2 sacs à 5 000, le client doit 4 000 » : 6 000 encaissés.
                draft.amount_paid = total - due
            else:
                draft.amount_paid = 0
        return draft

    if draft.amount_paid is not None:
        # Un montant encaissé explicite fait foi : on ne le convertit jamais en
        # « soldé », sinon une correction de prix rendrait le brouillon
        # incohérent (encaissé > total) et casserait la validation existante.
        return draft

    if draft.paid_in_full or not settled:
        return draft

    # Un règlement annoncé (« en cash », « en espèces ») sans montant partiel
    # signifie que le commerçant a encaissé le total.
    draft.paid_in_full = True
    return draft


def apply_unit_price_semantics(text: str, draft: SaleExtractionDraft) -> SaleExtractionDraft:
    """Le prix unitaire explicite ne doit jamais rester un « total » de ligne.

    « 4 sacs, l'unité est à 4000 » : certains modèles renvoient
    unit_price=4000 ET line_total=4000 (ou le montant en total seul), ce qui
    rend le brouillon incohérent (total ≠ quantité × unitaire) et le fait
    retomber sur un montant générique. Le backend tranche : avec un
    qualificatif unitaire dans le texte (« l'unité », « chacun », « par … »),
    le montant qualifié est un prix unitaire.
    """
    if not draft.is_sale or not draft.lines:
        return draft
    normalized = normalize_text(text)
    if not _UNIT_PRICE_QUALIFIER_RE.search(normalized):
        return draft
    amounts = {
        amount
        for m in _AMOUNT_RE.finditer(normalized)
        if (amount := _parse_amount(m.group(1))) is not None
    }
    for line in draft.lines:
        if line.quantity is None or float(line.quantity) <= 1:
            continue
        if (
            line.unit_price is not None
            and line.line_total is not None
            and line.unit_price == line.line_total
        ):
            line.line_total = None
            line.price_ambiguous = False
        elif (
            line.unit_price is None
            and line.line_total is not None
            and line.line_total in amounts
        ):
            line.unit_price = line.line_total
            line.line_total = None
            line.price_ambiguous = False
    return draft


def explicit_dates_from_text(text: str, today) -> tuple:
    """Dates explicites seulement (jamais inventées) : (transaction, échéance).

    « hier » / « avant-hier » / date passée → transaction ; « demain » /
    « dans X jours » / date future → échéance. Aucun marqueur = (None, None)."""
    normalized = normalize_text(text or "")
    transaction = None
    due = None
    if "avant-hier" in normalized or "avant hier" in normalized:
        transaction = today - timedelta(days=2)
    elif "hier" in normalized:
        transaction = today - timedelta(days=1)
    elif "aujourd'hui" in normalized or "aujourd’hui" in normalized or "ce jour" in normalized:
        transaction = today
    if "demain" in normalized:
        due = today + timedelta(days=1)
    m_days = re.search(r"\bdans\s+(\d{1,3})\s+jours?\b", normalized)
    if m_days:
        due = today + timedelta(days=int(m_days.group(1)))
    elif "semaine prochaine" in normalized or "la semaine prochaine" in normalized:
        due = today + timedelta(days=7)
    _months = {
        "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
        "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
    }
    m_month = re.search(
        r"\b(\d{1,2})(?:er)?\s+(" + "|".join(_months) + r")\b", normalized
    )
    m_numeric = m_month or re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-]\d{2,4})?\b", normalized)
    if m_numeric and (transaction is None or due is None):
        try:
            if m_month:
                cand = today.replace(
                    month=_months[m_month.group(2).lower()], day=int(m_month.group(1))
                )
            else:
                cand = today.replace(month=int(m_numeric.group(2)), day=int(m_numeric.group(1)))
        except (ValueError, IndexError):
            cand = None
        if cand is not None:
            if cand <= today and transaction is None:
                transaction = cand.date()
            elif cand > today and due is None:
                due = cand.date()
    return transaction, due


def compute_missing_fields(draft: SaleExtractionDraft) -> list[str]:
    """Champs indispensables absents, décidés côté backend (jamais par le modèle)."""
    if not draft.is_sale:
        return []
    missing: list[str] = []
    for line in draft.lines:
        if not (line.product_text or "").strip():
            missing.append("product")
        if line.quantity is None:
            missing.append("quantity")
        if line.unit_price is None and line.line_total is None:
            missing.append("unit_price")
    if draft.payment_method == "unknown" and not draft.paid_in_full:
        missing.append("payment_method")
    total_due = sum(
        (ln.line_total or ((ln.quantity or 0) * (ln.unit_price or 0)))
        for ln in draft.lines
    )
    if total_due and (draft.amount_paid or 0) < total_due and not draft.customer_name:
        missing.append("customer")
    return sorted(set(missing))


def compute_ambiguity(draft: SaleExtractionDraft) -> list[str]:
    """Ambiguïtés restantes, décidées côté backend."""
    if not draft.is_sale:
        return []
    ambiguity: list[str] = []
    if any(line.price_ambiguous for line in draft.lines):
        ambiguity.append("price_basis")
    if draft.payment_method == "unknown":
        ambiguity.append("payment_method")
    return ambiguity


def apply_ambiguous_amount_guard(
    text: str, draft: SaleExtractionDraft
) -> SaleExtractionDraft:
    """REG-C1 (tranche minimale) : clarifier au lieu de deviner sur la vente.

    Si le texte contient « 1m » (suffixe « m » seul) ou une forme
    « 1,5 million » / « 2 millions », on retire les prix lus et tout
    montant encaissé, on marque les lignes ambiguës : ``missing_fields``
    contient alors ``unit_price`` et le brouillon de vente demande le prix
    au lieu d'afficher un total inventé. Garde conservée intacte dans le
    lot parseur canonique (qui lit désormais 1 500 000 correctement) :
    filet de sécurité tant que son application dans
    ``message_processor`` n'est pas retrécie par son propre lot.
    """

    if not draft.is_sale or not draft.lines:
        return draft
    if not has_ambiguous_amount_pattern(text):
        return draft
    for line in draft.lines:
        line.unit_price = None
        line.line_total = None
        line.price_ambiguous = True
    draft.amount_paid = None
    draft.payment_received = None
    draft.missing_fields = compute_missing_fields(draft)
    draft.ambiguity = compute_ambiguity(draft)
    return draft


class SimulatedSaleExtractionProvider:
    """Deterministic French sale parser. No API call, no cost, fully testable."""

    name = "simulated"

    async def extract_sale(self, text: str, *, now: datetime | None = None) -> SaleExtractionDraft:
        original = (text or "").strip()
        normalized = normalize_text(original)
        if not normalized:
            return SaleExtractionDraft(is_sale=False)

        lines: list[ExtractedSaleLine] = []
        amount_paid: int | None = None
        paid_in_full = False
        payment_method = "unknown"

        for clause in _split_clauses(original):
            clause_norm = normalize_text(clause)
            if not clause_norm:
                continue

            # « J'ai payé 2000 de transport » est une dépense du commerçant,
            # jamais l'encaissement partiel d'une vente figurant dans le même
            # message. Sans ce garde-fou, ce montant devenait amount_paid.
            merchant_spending_clause = bool(
                re.search(
                    r"\b(?:j'ai|jai|je)\s+(?:ai\s+)?(?:paye|paie|achete)|"
                    r"\bnous\s+avons\s+(?:paye|paie|achete)",
                    clause_norm,
                )
            )
            if merchant_spending_clause:
                continue

            is_payment_clause = bool(
                re.search(r"\b(paye|paie|verse|versement|remis|regle|donne|rendu|rend)\b", clause_norm)
            )
            if is_payment_clause:
                amounts = list(_AMOUNT_RE.finditer(clause_norm))
                if amounts:
                    amount_paid = _parse_amount(amounts[0].group(1))
                else:
                    amount_paid = parse_amount_value(clause_norm)
                detected = _detect_payment_method(clause_norm)
                if detected != "unknown":
                    payment_method = detected
                    # « réglé en cash/mobile » sans montant explicite = payé
                    # intégralement (formulation naturelle).
                    if amounts == [] and amount_paid is None:
                        paid_in_full = True
                continue

            line = parse_product_phrase(clause)
            if line is not None:
                lines.append(line)
                if "comptant" in clause_norm or "tout paye" in clause_norm:
                    paid_in_full = True
                continue

            if "comptant" in clause_norm:
                paid_in_full = True
            detected = _detect_payment_method(clause_norm)
            if detected != "unknown":
                payment_method = detected

        if payment_method == "unknown":
            payment_method = _detect_payment_method(normalized)

        customer_name: str | None = None
        for pattern in _CUSTOMER_PATTERNS:
            m = pattern.search(normalized)
            if m:
                candidate = _clean_person_name(m.group(1))
                if candidate and not any(
                    line.product_text and candidate.lower() in line.product_text
                    for line in lines
                ):
                    customer_name = candidate
                    break
        if customer_name is None and any(w in normalized for w in _CREDIT_WORDS):
            m = re.search(r"\b([a-z][a-z'\-]+(?:\s+[a-z][a-z'\-]+){0,2})\s+me\s+doit\b", normalized)
            if m:
                customer_name = _clean_person_name(m.group(1))

        # An explicit paid amount always wins over the "comptant" shortcut.
        if amount_paid is not None:
            paid_in_full = False

        draft = SaleExtractionDraft(
            is_sale=bool(lines),
            lines=lines,
            amount_paid=amount_paid,
            paid_in_full=paid_in_full,
            payment_method=payment_method if payment_method in {"cash", "mobile_money"} else "unknown",
            customer_name=customer_name,
            confidence=0.9 if lines else 0.0,
        )
        ref_now = now or datetime.now(timezone.utc)
        tx_date, due_date = explicit_dates_from_text(original, ref_now.date())
        draft.transaction_date = draft.transaction_date or tx_date
        draft.due_date = draft.due_date or due_date
        draft.missing_fields = compute_missing_fields(draft)
        draft.ambiguity = compute_ambiguity(draft)
        return draft


_SYSTEM_PROMPT = """Tu es l'assistant commercial de BizSense AI, un outil de gestion pour de petits commerces à Lomé (Togo).
Tu dois UNIQUEMENT comprendre un message décrivant une vente de produits et renvoyer un JSON strict.
Règles:
- Ne calcule aucun total définitif, ne décide d'aucune écriture comptable.
- N'invente jamais un produit ni un prix: recopie ce que le commerçant a dit.
- "product_text" est le nom du produit tel que compris, sans quantité ni prix.
- "unit_price" est le prix unitaire en FCFA entier uniquement s'il est explicitement donné, sinon null.
- "line_total" est le total explicite de la ligne en FCFA, sinon null.
- "price_ambiguous" est true quand un prix est donné après « à » pour plusieurs unités sans préciser « chacun », « chaque », « l'unité » ou « par ... ».
- "quantity" est un nombre (peut être décimal) uniquement si explicitement donné, sinon null.
- "payment_method": cash, mobile_money ou unknown.
- « 2 sacs à 18000 » : 18000 n'est pas assez précis ; mets unit_price=18000 et price_ambiguous=true, sans calculer de total.
- « 2 sacs à 18000 chacun » : unit_price=18000, price_ambiguous=false.
- « 2 sacs pour 36000 » ou « 36000 au total » : line_total=36000, unit_price=null, price_ambiguous=false.
- Raccourcis des commerçants : « vdu » = vendu (is_sale=true) ; « momo », « flooz », « t-money » = payment_method mobile_money ; « 5k » = 5000, « 2.5k » = 2500.
- Pattern court « vdu 3 sacs de riz 1500 cash » (quantité + produit + montant, sans « à ») : quantity=3, product_text="sacs de riz", unit_price=1500, price_ambiguous=true. Ne totalise jamais toi-même : l'aperçu confirmera.
- « 4sacs de riz, l'unité est à 4000 » : quantity=4 (même accolée au produit), unit_price=4000, price_ambiguous=false. Ne mets JAMAIS le prix unitaire dans line_total.
- "amount_paid": montant encaissé, seulement s'il est annoncé comme payé/versé/donné (« il a payé 5000 »), sinon null.
- "paid_in_full": true si le commerçant dit comptant, tout payé, ou simplement « payé » (« payé en espèces ») sans montant partiel ni crédit ; sinon false.
- "customer_name": nom du client seulement s'il est explicitement mentionné, sinon null.
- "is_sale": true seulement si le message décrit une vente de produits identifiables.
- "intent": "sale" si is_sale, sinon null. "currency": "XOF" seulement si FCFA/XOF est mentionné, sinon null.
- "transaction_date" / "due_date" : dates ISO (AAAA-MM-JJ) uniquement si le message en mentionne une (« hier », « demain », « dans 3 jours », date écrite), calculées par rapport à la date du message fournie ; sinon null. N'invente jamais une date.
- "missing_fields" : noms des champs indispensables absents parmi product, quantity, unit_price, payment_method, customer. "ambiguity" : ambiguïtés restantes parmi price_basis, payment_method, customer.
Réponds uniquement avec un objet JSON conforme au schéma, sans texte autour.
Schéma:
{"is_sale": bool, "intent": "sale"|null, "lines": [{"product_text": str, "quantity": number|null, "unit": str|null, "unit_price": int|null, "line_total": int|null, "price_ambiguous": bool, "raw_excerpt": str|null}], "amount_paid": int|null, "payment_received": int|null, "paid_in_full": bool, "payment_method": "cash"|"mobile_money"|"unknown", "discount_total": int, "customer_name": str|null, "currency": "XOF"|null, "transaction_date": "AAAA-MM-JJ"|null, "due_date": "AAAA-MM-JJ"|null, "missing_fields": [str], "ambiguity": [str], "requires_confirmation": true, "notes": str|null, "confidence": number}"""


_DATE_MARKER_RE = re.compile(
    r"avant[-\s]hier|hier|aujourd'?hui|ce jour|demain|dans\s+\d{1,3}\s+jours?|"
    r"semaine prochaine|\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|"
    r"\d{1,2}(?:er)?\s+(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|"
    r"septembre|octobre|novembre|decembre)",
    re.IGNORECASE,
)


def ground_sale_draft(draft: SaleExtractionDraft, text: str) -> SaleExtractionDraft:
    """Garde de grounding minimale, client et dates seulement.

    - ``customer_name`` : conservé uniquement si ses jetons normalisés
      (accents ignorés) apparaissent dans le texte source ; sinon retiré
      (``None``), ce qui déclenche la clarification existante.
    - ``transaction_date``/``due_date`` : conservées uniquement si le texte
      contient un marqueur de date explicite ; sinon retirées.

    Les montants ne sont pas ancrés ici (travail d'analyseur séparé) :
    l'ambiguïté/paiement est déjà recalculée côté backend.
    """
    normalized_source = normalize_text(text or "")
    if draft.customer_name:
        source_tokens = set(re.findall(r"[a-z0-9']+", normalized_source))
        name_tokens = [
            token
            for token in re.findall(r"[a-z0-9']+", normalize_text(draft.customer_name))
            if len(token) >= 3
        ]
        if name_tokens and not all(token in source_tokens for token in name_tokens):
            draft.customer_name = None
    if draft.transaction_date is not None or draft.due_date is not None:
        if not _DATE_MARKER_RE.search(normalized_source):
            draft.transaction_date = None
            draft.due_date = None
    return draft


class OpenAISaleExtractionProvider:
    """Chat-completions compatible provider, configured only from backend env vars."""

    name = "openai_compatible"

    def __init__(
        self,
        *,
        api_key: str,
        api_url: str,
        model: str,
        timeout_seconds: float = 20.0,
        max_output_tokens: int | None = None,
        reasoning_effort: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
        provider: str = "openai",
    ) -> None:
        self.api_key = api_key
        self.api_url = api_url
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_output_tokens = max_output_tokens
        self.reasoning_effort = reasoning_effort
        self._transport = transport
        self._provider = provider

    async def extract_sale(self, text: str, *, now: datetime | None = None) -> SaleExtractionDraft:
        if not self.api_key or not self.api_url:
            raise SaleExtractionUnavailable("sale extraction provider is not configured")

        payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Date du message : {now.date().isoformat()}\n{(text or '').strip()}"
                        if now is not None
                        else (text or "").strip()
                    ),
                },
            ],
        }
        if self.max_output_tokens:
            payload["max_tokens"] = self.max_output_tokens
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        try:
            response = await _ai_gateway.execute_http_call(
                method="POST",
                url=self.api_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json_payload=payload,
                timeout_seconds=self.timeout_seconds,
                transport=self._transport,
                provider=self._provider,
                model=self.model,
                feature="extract_sale",
                call_type="llm",
            )
        except httpx.HTTPError as exc:
            raise SaleExtractionUnavailable("sale extraction provider unreachable") from exc
        except (AIRequestRejected, AIGatewayError) as exc:
            # C1 : un modèle non autorisé ou un quota atteint n'entraîne aucun
            # appel ; la vente retombe sur l'analyseur déterministe.
            raise SaleExtractionUnavailable("sale extraction provider rejected") from exc

        if response.status_code >= 400:
            raise SaleExtractionUnavailable(
                f"sale extraction provider error ({response.status_code})"
            )

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            if isinstance(content, list):  # some compatible providers return blocks
                content = "".join(
                    part.get("text", "") for part in content if isinstance(part, dict)
                )
            parsed = json.loads(content)
            draft = SaleExtractionDraft.model_validate(parsed)
            return ground_sale_draft(draft, (text or "").strip())
        except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValueError) as exc:
            raise SaleExtractionInvalidResponse("invalid sale extraction response") from exc


class FallbackSaleExtractionProvider:
    """Provider IA avec repli sur l'analyseur déterministe gratuit."""

    def __init__(
        self, primary: SaleExtractionProvider, fallback: SaleExtractionProvider
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.name = primary.name

    async def extract_sale(self, text: str, *, now: datetime | None = None) -> SaleExtractionDraft:
        try:
            return await self.primary.extract_sale(text, now=now)
        except SaleExtractionError as exc:
            logger.warning("Sale extraction falls back to rules (%s)", type(exc).__name__)
            return await self.fallback.extract_sale(text, now=now)


def build_sale_extraction_provider(
    *,
    provider: str,
    api_key: str,
    api_url: str,
    model: str,
    timeout_seconds: float,
    max_output_tokens: int | None = None,
    reasoning_effort: str = "",
) -> SaleExtractionProvider | None:
    name = (provider or "").strip().lower()
    if name in {"", "none", "disabled"}:
        return None
    if name == "simulated":
        return SimulatedSaleExtractionProvider()
    if name in {"openai", "openai_compatible", "llm"}:
        return OpenAISaleExtractionProvider(
            api_key=api_key,
            api_url=api_url,
            model=model,
            timeout_seconds=timeout_seconds,
        )
    if name == "rodium":
        rules = SimulatedSaleExtractionProvider()
        if not api_key:
            return rules
        return FallbackSaleExtractionProvider(
            OpenAISaleExtractionProvider(
                api_key=api_key,
                api_url=api_url,
                model=model,
                timeout_seconds=timeout_seconds,
                max_output_tokens=max_output_tokens,
                reasoning_effort=reasoning_effort,
                provider="rodium",
            ),
            rules,
        )
    return None


def parse_amount_value(text: str) -> int | None:
    normalized = normalize_text(text)
    match = _AMOUNT_RE.search(normalized)
    if match:
        # Lettre collée juste après le montant (« 15h30m », « 5kg ») : ce
        # n'est pas un montant lu partiellement, on clarifie (``None``).
        if match.end() < len(normalized) and normalized[match.end()].isalpha():
            return None
        return _parse_amount(match.group(1))
    return first_french_amount(normalized) or parse_leading_french_number(normalized)


def parse_quantity_value(text: str) -> Decimal | None:
    normalized = normalize_text(text).strip(" .,!?:;")
    if not normalized:
        return None
    direct = _parse_quantity(normalized)
    if direct is not None:
        return direct
    match = _QTY_AT_START_RE.match(normalized) or re.match(
        r"^(\d+(?:[.,]\d+)?|" + "|".join(_QTY_WORDS) + r")\b", normalized
    )
    if not match:
        return None
    return _parse_quantity(match.group(1))


_TEMPORAL_WORDS = {
    "aujourd",
    "aujourd'hui",
    "aujourdhui",
    "hier",
    "demain",
    "matin",
    "soir",
    "nuit",
    "semaine",
    "mois",
}
_NUM_THEN_WORD_RE = re.compile(
    r"(?<!\d)\d{1,3}(?:[ \u00a0]\d{3})*(?:[.,]\d+)?(?!\d)\s+([a-z][a-z'\-]*)"
)
_NON_PRODUCT_WORDS = _TEMPORAL_WORDS | {
    "a",
    "au",
    "aux",
    "avec",
    "cash",
    "cfa",
    "client",
    "cliente",
    "credit",
    "dans",
    "de",
    "des",
    "dette",
    "du",
    "en",
    "espece",
    "especes",
    "et",
    "f",
    "fcfa",
    "franc",
    "francs",
    "liquide",
    "par",
    "paye",
    "pour",
    "sur",
    "verse",
    "xof",
}
_PARTITIVE_HINT_RE = re.compile(r"\b(?:du|de\s+la|de\s+l'|des)\s+[a-z]")


def looks_like_sale_description(text: str | None) -> bool:
    """Cheap gate before calling any provider (avoids LLM cost on greetings).

    A standalone amount ("j'ai vendu 25 000 aujourd'hui") is not a product sale:
    it must keep flowing through the existing simple transaction pipeline.
    """

    normalized = normalize_text(text)
    if not normalized:
        return False
    client_purchase = bool(_CLIENT_PURCHASE_HINT_RE.search(normalized))
    if not _SALE_HINT_RE.search(normalized) and not client_purchase:
        return False
    if re.search(r"\b(?:" + "|".join(_QTY_WORDS) + r")\b", normalized):
        return True
    if _PARTITIVE_HINT_RE.search(normalized):
        return True
    for match in _NUM_THEN_WORD_RE.finditer(normalized):
        if match.group(1) not in _NON_PRODUCT_WORDS:
            return True
    # Quantité accolée au produit (« 4sacs de riz »), fréquente en saisie rapide.
    if re.search(r"(?<!\d)\d{1,3}[a-zà-ÿ]{2,}", normalized):
        return True
    return False
