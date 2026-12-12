"""REG-C1 (Lot 1 remainder) : corpus du parseur canonique, voie vente.

Invariant : **zéro montant silencieusement faux** sur la voie vente.
Toute forme que le parseur ne peut pas lire sans ambiguïté vaut ``None``
(clarification), jamais une valeur approchée recollée chiffre à chiffre.

Sémantique canonique alignée sur la voie générique
(``transaction_extraction`` + ``french_numbers``) quand elle est sûre :

- groupes de milliers : « 25 500 », « 25.500 », « 1,500 », « 1.500.000 » ;
- décimale (virgule/point) **uniquement** multipliée par « k » ou par une
  échelle (« 2,5k » → 2 500, « 1,5 million » → 1 500 000), avec résultat
  entier exact vérifié en ``Decimal`` ;
- échelles en toutes lettres (« quinze mille », « un million ») via
  ``french_numbers.parse_french_number`` (rejette les échelles répétées).

Divergences volontaires avec la voie générique (plus strictes, jamais
silencieuses) :

- décimale nue (« 30000,5 », « 1,5 », « 2500,75 ») → ``None`` là où le
  générique recolle (« 300005 ») ;
- forme « milliers » + « k »/échelle (« 1,500k », « 1,500 million »)
  → ``None`` : 1,5k ou 1500k ? 1,5 million ou 1500 millions ? ;
- séparateurs mixtes ou groupes irréguliers (« 1.500,000 », « 25 50 »)
  → ``None`` ;
- « 1 500 mille » → 1 500 000 (groupe d'espaces lu comme milliers) là où
  ``french_numbers`` seul additionne les jetons (501 000).

La garde REG-C1 appliquée dans ``message_processor`` (hors périmètre de ce
lot) et la garde REG-H3 dans ``apply_payment_semantics`` restent intactes :
au niveau du pipeline complet, « 1,5 million » clarifie toujours plutôt
qu'écrire, mais le parseur de vente lui-même lit désormais la valeur
correcte — la garde devient un filet sans objet à retirer dans un lot
ultérieur, sans qu'aucun montant faux ne transite en attendant.

MEDIUM-2 : le « m » seul espacé (« à 1 m », « à 1,5 m ») est ambigu comme
le « m » collé — jamais 1 / 15 FCFA. En revanche « 3m de satin » (mètres,
quantité accolée) et « 15h30m » (heure) ne sont pas des montants : le
pattern de garde ne les flagge plus, donc un prix correct (« … à 5000 »)
n'est plus détruit. Note connue : la quantité accolée « 3m » laisse
« m de satin » dans le texte produit (comportement préexistant des
quantités accolées) — le montant, lui, est préservé.
"""

import asyncio
from decimal import Decimal

import pytest

from app.ai.sale_extraction import (
    SimulatedSaleExtractionProvider,
    _parse_amount,
    apply_ambiguous_amount_guard,
    apply_payment_semantics,
    has_ambiguous_amount_pattern,
    parse_amount_value,
    parse_product_phrase,
)
from app.schemas.sale_extraction import ExtractedSaleLine, SaleExtractionDraft

# ---------------------------------------------------------------------------
# _parse_amount : formes lues correctement
# ---------------------------------------------------------------------------

_CORRECT_AMOUNTS = [
    ("1,5 million", 1500000),
    ("1.5 million", 1500000),
    ("2 millions", 2000000),
    ("1 million", 1000000),
    ("15 million", 15000000),
    ("1,25 million", 1250000),
    ("1 million 500 mille", 1500000),
    ("2,5k", 2500),
    ("2.5k", 2500),
    ("5k", 5000),
    ("5K", 5000),
    ("0,5k", 500),
    ("1,5k", 1500),
    ("1,25k", 1250),
    ("10k fcfa", 10000),
    ("8500", 8500),
    ("500", 500),
    ("25 500", 25500),
    ("25.500", 25500),
    ("1 500 000", 1500000),
    ("1.500.000", 1500000),
    ("1,500,000", 1500000),
    ("30,000", 30000),
    ("1,500", 1500),
    ("8500 fcfa", 8500),
    ("13500f", 13500),
    ("25 500 fcfa", 25500),
    ("30 mille", 30000),
    ("2,5 mille", 2500),
    ("15 mille", 15000),
    ("1 500 mille", 1500000),
    ("un million", 1000000),
    ("quinze mille", 15000),
    ("cinq cents", 500),
    ("deux millions cinq cent mille", 2500000),
]


@pytest.mark.parametrize(("raw", "expected"), _CORRECT_AMOUNTS)
def test_sale_parse_amount_correct_forms(raw, expected):
    assert _parse_amount(raw) == expected


# ---------------------------------------------------------------------------
# _parse_amount : formes ambiguës ou invalides -> None (jamais un faux montant)
# ---------------------------------------------------------------------------

_AMBIGUOUS_AMOUNTS = [
    "30000,5",  # décimale nue non entière : surtout pas 300005
    "30000.5",
    "2500,75",
    "30000,500",  # 1er groupe > 3 chiffres + groupe de 3 : ni milliers ni décimale sûre
    "1,5",  # décimale nue : surtout pas 15
    "2,5",
    "12,50",
    "1m",  # « m » seul : million ? mille ? mètre ? -> clarification
    "1 m",  # MEDIUM-2 : « m » espacé, ambigu aussi
    "1,5 m",
    "2m",
    "15h30m",  # heure, pas un montant : jamais lu 15
    "mille mille",  # échelles répétées (rejeté par french_numbers)
    "million million",
    "cinq mille mille",
    "1,500k",  # 1,5k ou 1500k ?
    "1,500 million",  # 1,5 million ou 1500 millions ?
    "25 50",  # groupe de milliers irrégulier
    "1.500,000",  # séparateurs mixtes
    "1,2345k",  # 1234,5 non entier
    "0k",
    "0",
    "",
    "abc",
    "1km",
]


@pytest.mark.parametrize("raw", _AMBIGUOUS_AMOUNTS)
def test_sale_parse_amount_ambiguous_forms_return_none(raw):
    assert _parse_amount(raw) is None


# ---------------------------------------------------------------------------
# parse_amount_value : même canonique sur les formes clés
# ---------------------------------------------------------------------------

_PARSE_AMOUNT_VALUE_CASES = [
    ("1,5 million", 1500000),
    ("2 millions", 2000000),
    ("30 mille", 30000),
    ("2,5k", 2500),
    ("25 500", 25500),
    ("25.500", 25500),
    ("un million", 1000000),
    ("quinze mille", 15000),
    ("13500f", 13500),
    ("30000,5", None),
    ("1,5", None),
    ("1m", None),
    ("1 m", None),
    ("1,5 m", None),
    ("15h30m", None),
    ("mille mille", None),
    ("1,500k", None),
]


@pytest.mark.parametrize(("raw", "expected"), _PARSE_AMOUNT_VALUE_CASES)
def test_sale_parse_amount_value_aligns_with_parse_amount(raw, expected):
    assert parse_amount_value(raw) == expected


# ---------------------------------------------------------------------------
# parse_product_phrase : le prix d'une ligne de vente, bout en bout
# ---------------------------------------------------------------------------

_PHRASE_PRICE_CASES = [
    # (phrase, unit_price attendu, line_total attendu)
    ("2 sacs de riz à 1,5 million", 1500000, None),
    ("2 sacs de riz à 1.5 million", 1500000, None),
    ("2 sacs de riz à 2 millions", 2000000, None),
    ("2 sacs de riz à 2,5k", 2500, None),
    ("2 sacs de riz à 5k", 5000, None),
    ("2 sacs de riz à 30 mille", 30000, None),
    ("1 sac de riz à 25.500", 25500, None),
    ("2 sacs de riz à 25 500", 25500, None),
    ("2 sacs de riz à 8500", 8500, None),
    ("2 sacs de riz à cinq mille", 5000, None),
    ("2 sacs de riz pour 1,5 million", None, 1500000),
    ("2 sacs de riz pour 2 millions", None, 2000000),
    ("2 sacs de riz pour 25.500", None, 25500),
    ("3 sacs de riz 1500 cash", 1500, None),  # raccourci existant, inchangé
    ("3 sacs de riz 2,5k cash", 2500, None),
    ("3 sacs de riz 30 mille cash", 30000, None),
]


@pytest.mark.parametrize(("phrase", "unit_price", "line_total"), _PHRASE_PRICE_CASES)
def test_sale_phrase_price_is_canonical(phrase, unit_price, line_total):
    line = parse_product_phrase(phrase)
    assert line is not None, phrase
    assert line.product_text == "riz", phrase
    assert line.unit_price == unit_price, phrase
    assert line.line_total == line_total, phrase


_PHRASE_AMBIGUOUS_CASES = [
    "2 sacs de riz à 1m",
    "1 sac de riz à 1 m",
    "1 sac de riz à 1,5 m",
    "2 sacs de riz à 30000,5",
    "2 sacs de riz à 1,5",
    "2 sacs de riz à mille mille",
    "2 sacs de riz à 1,500k",
]


@pytest.mark.parametrize("phrase", _PHRASE_AMBIGUOUS_CASES)
def test_sale_phrase_ambiguous_price_is_none_never_guessed(phrase):
    line = parse_product_phrase(phrase)
    assert line is not None, phrase
    # Le produit reste propre (le montant tenté est consommé) mais aucun
    # prix n'est inventé : la clarification demandera le prix.
    assert line.product_text == "riz", phrase
    assert line.unit_price is None, phrase
    assert line.line_total is None, phrase
    assert line.unit_price != 1, phrase
    assert line.unit_price != 15, phrase
    assert line.unit_price != 300005, phrase


# ---------------------------------------------------------------------------
# SimulatedSaleExtractionProvider : bout en bout (hors garde message_processor)
# ---------------------------------------------------------------------------


def _extract(text: str) -> SaleExtractionDraft:
    provider = SimulatedSaleExtractionProvider()
    return asyncio.run(provider.extract_sale(text))


def test_sale_provider_million_price_is_canonical_not_fifteen():
    draft = _extract("J'ai vendu 2 sacs de riz à 1,5 million en cash")
    assert draft.is_sale and draft.lines
    assert draft.lines[0].unit_price == 1500000
    assert draft.lines[0].unit_price != 15


def test_sale_provider_dot_thousands_price_is_canonical():
    draft = _extract("J'ai vendu 2 sacs de riz à 25.500 en cash")
    assert draft.is_sale and draft.lines
    assert draft.lines[0].unit_price == 25500


def test_sale_provider_k_amount_paid_is_canonical():
    draft = _extract("J'ai vendu 2 sacs de riz à 2,5k chacun, il a payé 5k")
    assert draft.is_sale and draft.lines
    assert draft.lines[0].unit_price == 2500
    assert draft.amount_paid == 5000


def test_sale_provider_ambiguous_price_never_becomes_one_franc():
    draft = _extract("J'ai vendu 2 sacs de riz à 1m en cash")
    assert draft.is_sale and draft.lines
    assert draft.lines[0].unit_price is None
    assert draft.lines[0].unit_price != 1


# ---------------------------------------------------------------------------
# REG-H3 / garde REG-C1 : comportements inchangés dans ce lot
# ---------------------------------------------------------------------------


def _draft(*, quantity: int, unit_price: int, ambiguous: bool) -> SaleExtractionDraft:
    return SaleExtractionDraft(
        is_sale=True,
        lines=[
            ExtractedSaleLine(
                product_text="riz",
                quantity=Decimal(quantity),
                unit="sac",
                unit_price=unit_price,
                price_ambiguous=ambiguous,
            )
        ],
        payment_method="unknown",
    )


def test_reg_h3_ambiguous_price_basis_still_never_derives_amount_paid():
    text = "J'ai vendu 2 sacs de riz à 15000, le client doit encore 10000"
    result = apply_payment_semantics(text, _draft(quantity=2, unit_price=15000, ambiguous=True))
    assert result.amount_paid is None


def test_reg_h3_million_text_still_never_derives_amount_paid():
    # Le parseur lit 1 500 000, mais « à 1,5 million » sans « l'unité » reste
    # price_ambiguous en pipeline réel : REG-H3 interdit alors la dérivation
    # total − dû. amount_paid reste None, rien n'est inventé. (La garde
    # « million » retirée ne change rien : c'est le flag d'ambiguïté qui bloque.)
    text = "J'ai vendu 1 sac de riz à 1,5 million, le client doit encore 500 000"
    draft = _draft(quantity=1, unit_price=1500000, ambiguous=True)
    result = apply_payment_semantics(text, draft)
    assert result.amount_paid is None
    assert result.amount_paid != 1000000


def test_reg_h3_unambiguous_price_still_derives_amount_paid():
    text = "J'ai vendu 1 sac de riz à 30000, le client doit encore 10000"
    result = apply_payment_semantics(text, _draft(quantity=1, unit_price=30000, ambiguous=False))
    assert result.amount_paid == 20000


def test_reg_c1_guard_still_clears_single_m_sale_draft():
    draft = _extract("J'ai vendu 2 sacs de riz à 1m en cash")
    assert draft.lines
    guarded = apply_ambiguous_amount_guard(
        "J'ai vendu 2 sacs de riz à 1m en cash", draft
    )
    assert guarded.lines[0].unit_price is None
    assert guarded.lines[0].price_ambiguous is True
    assert "unit_price" in guarded.missing_fields


# ---------------------------------------------------------------------------
# MEDIUM-2 : « m » espacé en contexte prix, et faux positifs mètres/heure
# ---------------------------------------------------------------------------


def test_medium2_spaced_single_m_after_price_marker_is_none_not_one_franc():
    text = "J'ai vendu 1 sac de riz à 1 m en cash"
    draft = _extract(text)
    assert draft.is_sale and draft.lines
    # Parseur : jamais 1 FCFA silencieux (le bug MEDIUM-2 pré-fix).
    assert draft.lines[0].unit_price is None
    assert draft.lines[0].unit_price != 1
    # Garde : le « m » espacé est aussi flaggé (filet pour brouillons LLM).
    assert has_ambiguous_amount_pattern(text)
    guarded = apply_ambiguous_amount_guard(text, draft)
    assert guarded.lines[0].unit_price is None
    assert guarded.lines[0].price_ambiguous is True
    assert "unit_price" in guarded.missing_fields


def test_medium2_spaced_decimal_m_is_none_not_fifteen():
    text = "J'ai vendu 1 sac de riz à 1,5 m en cash"
    draft = _extract(text)
    assert draft.is_sale and draft.lines
    assert draft.lines[0].unit_price is None
    assert draft.lines[0].unit_price != 15
    assert has_ambiguous_amount_pattern(text)


def test_medium2_metres_of_fabric_do_not_destroy_correct_price():
    # « 3m de satin » = 3 mètres (quantité), pas un montant ambigu :
    # le prix correct 5000 doit être préservé, garde comprise.
    line = parse_product_phrase("3m de satin à 5000")
    assert line is not None
    assert line.quantity == Decimal(3)
    assert line.unit_price == 5000

    text = "J'ai vendu 3m de satin à 5000 en cash"
    assert not has_ambiguous_amount_pattern(text)
    draft = _extract(text)
    assert draft.is_sale and draft.lines
    assert draft.lines[0].unit_price == 5000
    guarded = apply_ambiguous_amount_guard(text, draft)
    assert guarded.lines[0].unit_price == 5000


def test_medium2_time_15h30m_is_not_money_and_preserves_price():
    text = "J'ai vendu 2 sacs de riz à 5000 en cash à 15h30m"
    assert _parse_amount("15h30m") is None
    assert parse_amount_value("15h30m") is None
    assert not has_ambiguous_amount_pattern(text)
    draft = _extract(text)
    assert draft.is_sale and draft.lines
    assert draft.lines[0].unit_price == 5000
    guarded = apply_ambiguous_amount_guard(text, draft)
    assert guarded.lines[0].unit_price == 5000
