"""Analyse des nombres exprimés en lettres dans les messages commerciaux.

Les commerçants écrivent rarement « 15 000 » : ils dictent « quinze mille
francs ». Ce module isole cette conversion pour que l'extraction générique et
la compréhension des ventes utilisent exactement les mêmes règles.

Il ne devine jamais un montant à partir d'un mot isolé : une séquence sans
« mille », « million », devise ou contexte monétaire explicite est ignorée.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

_UNITS: dict[str, int] = {
    "zero": 0,
    "un": 1,
    "une": 1,
    "deux": 2,
    "trois": 3,
    "quatre": 4,
    "cinq": 5,
    "six": 6,
    "sept": 7,
    "huit": 8,
    "neuf": 9,
    "dix": 10,
    "onze": 11,
    "douze": 12,
    "treize": 13,
    "quatorze": 14,
    "quinze": 15,
    "seize": 16,
    "dix-sept": 17,
    "dix-huit": 18,
    "dix-neuf": 19,
}
_TENS: dict[str, int] = {
    "vingt": 20,
    "trente": 30,
    "quarante": 40,
    "cinquante": 50,
    "soixante": 60,
}
_COMPOUNDS: dict[str, int] = {}

for _base in (20, 30, 40, 50, 60):
    _word = {20: "vingt", 30: "trente", 40: "quarante", 50: "cinquante", 60: "soixante"}[_base]
    _COMPOUNDS[_word] = _base
    for _unit in range(1, 10):
        _unit_word = {1: "un", 2: "deux", 3: "trois", 4: "quatre", 5: "cinq", 6: "six", 7: "sept", 8: "huit", 9: "neuf"}[_unit]
        _joiner = "et-" if _unit == 1 and _base < 70 else "-"
        _COMPOUNDS[f"{_word}{_joiner}{_unit_word}"] = _base + _unit

_COMPOUNDS.update(
    {
        "soixante-dix": 70,
        "soixante-et-onze": 71,
        "soixante-douze": 72,
        "soixante-treize": 73,
        "soixante-quatorze": 74,
        "soixante-quinze": 75,
        "soixante-seize": 76,
        "soixante-dix-sept": 77,
        "soixante-dix-huit": 78,
        "soixante-dix-neuf": 79,
        "quatre-vingt": 80,
        "quatre-vingts": 80,
        "quatre-vingt-un": 81,
        "quatre-vingt-deux": 82,
        "quatre-vingt-trois": 83,
        "quatre-vingt-quatre": 84,
        "quatre-vingt-cinq": 85,
        "quatre-vingt-six": 86,
        "quatre-vingt-sept": 87,
        "quatre-vingt-huit": 88,
        "quatre-vingt-neuf": 89,
        "quatre-vingt-dix": 90,
        "quatre-vingt-onze": 91,
        "quatre-vingt-douze": 92,
        "quatre-vingt-treize": 93,
        "quatre-vingt-quatorze": 94,
        "quatre-vingt-quinze": 95,
        "quatre-vingt-seize": 96,
        "quatre-vingt-dix-sept": 97,
        "quatre-vingt-dix-huit": 98,
        "quatre-vingt-dix-neuf": 99,
    }
)

_SMALL_WORDS = {**_UNITS, **_TENS, **_COMPOUNDS}
_SCALES = {
    "cent": 100,
    "cents": 100,
    "mille": 1000,
    "millier": 1000,
    "milliers": 1000,
    "million": 1_000_000,
    "millions": 1_000_000,
    "milliard": 1_000_000_000,
    "milliards": 1_000_000_000,
}
_LARGE_SCALES = {"mille", "millier", "milliers", "million", "millions", "milliard", "milliards"}
_CURRENCIES = {"franc", "francs", "fcfa", "cfa", "f", "xof"}
_MONEY_CONTEXT = {
    "pour",
    "coute",
    "coutent",
    "paye",
    "payes",
    "paie",
    "depense",
    "depenses",
    "recu",
    "recois",
    "reste",
    "doit",
    "valent",
    "chacun",
    "chaque",
    "environ",
    "prix",
    "montant",
}
# Le tokeniseur accepte aussi les chiffres : les commerçants mélangent très
# souvent les deux écritures (« 30 mille », « 1,5 million »). Sans cela,
# « 30 mille » était lu comme le seul mot « mille », donc 1 000.
_TOKEN_RE = re.compile(r"[a-z]+(?:-[a-z]+)*|\d+(?:[.,]\d+)?", re.IGNORECASE)
_NUMERIC_TOKEN_RE = re.compile(r"^\d+(?:[.,]\d+)?$")
_SCALE_AFTER_NUMBER_RE = re.compile(
    r"^\s*(mille|millier|milliers|million|millions|milliard|milliards)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class WordAmount:
    amount: int
    text: str
    start: int = 0
    end: int = 0


def normalize_french_text(value: str | None) -> str:
    text = (value or "").strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("’", "'").replace("`", "'")
    return re.sub(r"\s+", " ", text)


def _is_number_token(token: str) -> bool:
    return (
        token in _SMALL_WORDS
        or token in _SCALES
        or bool(_NUMERIC_TOKEN_RE.fullmatch(token))
    )


def _numeric_token_value(token: str) -> Decimal | None:
    """Valeur d'un token numérique, sans jamais confondre 2,5k et 25."""
    cleaned = token.replace(",", ".")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return value if value >= 0 else None


def parse_french_number(words: str | None) -> int | None:
    """Convertit une suite de mots et/ou de chiffres (« 30 mille ») en entier."""
    tokens = [t for t in normalize_french_text(words).split() if t]
    if not tokens:
        return None

    # Rejet explicite d'échelles répétées consécutives (« mille mille »,
    # « million million ») : une phrase invalide n'est jamais transformée en
    # un montant approximatif. Les échelles distinctes (million + mille)
    # restent possibles.
    scale_groups = {
        "mille": "mille",
        "millier": "mille",
        "milliers": "mille",
        "million": "million",
        "millions": "million",
        "milliard": "milliard",
        "milliards": "milliard",
    }
    aliases: dict[str, set[str]] = {
        "mille": {"mille", "millier", "milliers"},
        "million": {"million", "millions"},
        "milliard": {"milliard", "milliards"},
    }
    for token_index, token in enumerate(tokens[:-1]):
        group = scale_groups.get(token)
        if group is None:
            continue
        following_index = token_index + 1
        if tokens[following_index] == "et" and following_index + 1 < len(tokens):
            following_index += 1
        if (
            following_index < len(tokens)
            and tokens[following_index] in aliases[group]
        ):
            return None

    total: Decimal | int = 0
    current: Decimal | int = 0
    for token in tokens:
        if token == "et":
            continue
        if _NUMERIC_TOKEN_RE.fullmatch(token):
            numeric = _numeric_token_value(token)
            if numeric is None:
                return None
            current += numeric
            continue
        if token in _SMALL_WORDS:
            current += _SMALL_WORDS[token]
            continue
        if token in {"cent", "cents"}:
            current = (current if current > 0 else Decimal(1)) * 100
            continue
        if token in {"mille", "millier", "milliers"}:
            total += (current if current > 0 else Decimal(1)) * 1000
            current = 0
            continue
        if token in {"million", "millions"}:
            total = (
                Decimal(total) + (current if current > 0 else Decimal(1))
            ) * 1_000_000
            current = 0
            continue
        if token in {"milliard", "milliards"}:
            total = (
                Decimal(total) + (current if current > 0 else Decimal(1))
            ) * 1_000_000_000
            current = 0
            continue
        return None

    value = Decimal(total) + Decimal(current)
    if value <= 0:
        return None
    if value != value.to_integral_value():
        return None
    return int(value)

def find_word_amounts(text: str | None) -> list[WordAmount]:
    """Retourne les montants en lettres explicitement monétaires.

    Une séquence comme « deux sacs » n'est pas un montant. Seules les suites
    contenant une échelle large, suivies d'une devise, ou placées dans un
    contexte monétaire explicite sont retenues.
    """
    normalized = normalize_french_text(text)
    tokens = [(m.group(0), m.start(), m.end()) for m in _TOKEN_RE.finditer(normalized)]
    amounts: list[WordAmount] = []
    index = 0
    while index < len(tokens):
        token = tokens[index][0]
        if not _is_number_token(token):
            index += 1
            continue

        start_index = index
        sequence: list[str] = []
        while index < len(tokens):
            current = tokens[index][0]
            if _is_number_token(current):
                sequence.append(current)
                index += 1
                continue
            if (
                current == "et"
                and sequence
                and index + 1 < len(tokens)
                and _is_number_token(tokens[index + 1][0])
            ):
                sequence.append(current)
                index += 1
                continue
            break

        amount = parse_french_number(" ".join(sequence))
        if amount is None:
            continue

        previous = tokens[start_index - 1][0] if start_index > 0 else ""
        following = tokens[index][0] if index < len(tokens) else ""
        has_large_scale = any(part in _LARGE_SCALES for part in sequence)
        has_currency = following in _CURRENCIES
        has_context = previous in _MONEY_CONTEXT or following in _MONEY_CONTEXT
        has_digit = any(_NUMERIC_TOKEN_RE.fullmatch(part) for part in sequence)
        # Les nombres purement numériques (« 30 000 ») sont déjà lus par
        # l'extracteur d'AMOUNT_TOKEN_RE : ce module ne doit pas les dupliquer.
        if has_digit and not has_large_scale:
            continue
        # Un petit mot isolé (« un transport ») n'est pas un montant, sauf devise
        # explicite. Les vrais petits prix sont en général en chiffres.
        if amount < 50 and not has_currency:
            continue
        if has_large_scale or has_currency or has_context:
            amounts.append(
                WordAmount(
                    amount=amount,
                    text=" ".join(sequence),
                    start=tokens[start_index][1],
                    end=tokens[index - 1][2],
                )
            )
    return amounts


def parse_leading_french_number(text: str | None) -> int | None:
    """Convertit une expression qui *commence* par un nombre en lettres.

    Utile pour une queue de prix déjà identifiée (« cinq cents cash ») où le
    contexte monétaire n'a plus besoin d'être deviné.
    """
    tokens = normalize_french_text(text).split()
    sequence: list[str] = []
    for token in tokens:
        if _is_number_token(token) or (
            token == "et" and sequence and len(tokens) > len(sequence)
        ):
            sequence.append(token)
            continue
        break
    return parse_french_number(" ".join(sequence)) if sequence else None


def first_amount(text: str | None) -> int | None:
    """Premier montant en lettres détecté, ou ``None``."""
    matches = find_word_amounts(text)
    return matches[0].amount if matches else None
