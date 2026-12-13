"""Tests RC1 §5 : helper pur de conversion d'unités de conditionnement.

Couvre la division vente->achat, la multiplication achat->vente, l'identité,
le cas hérité (unité source absente), la normalisation des unités
(pluriel/casse/espaces), et tous les cas de refus (facteur absent ou nul,
unité tierce, stock tiers, quantité <= 0 ou invalide).
"""

from decimal import Decimal

import pytest

from app.services.stock_conversion import convert_to_stock_unit, normalize_unit_key

# Trio de référence : carton d'achat de 12 bouteilles de vente.
TRIO = dict(
    stock_unit="carton",
    purchase_unit="carton",
    sale_unit="bouteille",
    units_per_package=12,
)


def _convert(quantity, from_unit, **overrides):
    kwargs = {**TRIO, **overrides}
    return convert_to_stock_unit(quantity, from_unit, **kwargs)


# ---------------------------------------------------------------------------
# normalize_unit_key
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, None),
        ("", None),
        ("   ", None),
        (" \t\n ", None),
        ("bouteille", "bouteille"),
        ("bouteilles", "bouteille"),
        ("sacs", "sac"),
        ("carton", "carton"),
        ("CARTONS", "carton"),
        ("Bouteilles", "bouteille"),
        ("  Carton  ", "carton"),
        ("carton de lait", "carton de lait"),
        ("carton   de\tlait", "carton de lait"),
        ("  carton   de   lait  ", "carton de lait"),
        # len <= 3 : pas de retrait du 's' final.
        ("bus", "bus"),
        ("sac", "sac"),
        # Un seul 's' retiré, jamais plus.
        ("bouteilless", "bouteilles"),
    ],
)
def test_normalize_unit_key(raw, expected):
    assert normalize_unit_key(raw) == expected


@pytest.mark.parametrize("raw", [123, 12.5, True, ["carton"], {"u": "carton"}, object()])
def test_normalize_unit_key_bad_types_return_none(raw):
    assert normalize_unit_key(raw) is None


# ---------------------------------------------------------------------------
# Conversions principales
# ---------------------------------------------------------------------------


def test_sale_to_purchase_divides_by_factor():
    # Stock en cartons, quantité en bouteilles : 3 / 12 = 0.25 carton.
    result = _convert(3, "bouteille")
    assert result == Decimal("0.25")
    assert isinstance(result, Decimal)


def test_purchase_to_sale_multiplies_by_factor():
    # Stock en bouteilles, quantité en cartons : 2 * 12 = 24 bouteilles.
    result = _convert(
        2,
        "carton",
        stock_unit="bouteille",
        purchase_unit="carton",
        sale_unit="bouteille",
    )
    assert result == Decimal("24")


def test_same_unit_is_identity():
    # Déjà en unité de stock : quantité inchangée.
    assert _convert(5, "carton") == Decimal("5")
    assert _convert(Decimal("7.5"), "carton") == Decimal("7.5")


def test_none_from_unit_is_legacy_stock_quantity():
    assert _convert(4, None) == Decimal("4")
    # Même sans trio ni facteur : cas hérité, unité de stock supposée.
    assert (
        convert_to_stock_unit(
            4,
            None,
            stock_unit=None,
            purchase_unit=None,
            sale_unit=None,
            units_per_package=None,
        )
        == Decimal("4")
    )


@pytest.mark.parametrize("empty_from", ["", "   ", " \t "])
def test_empty_from_unit_is_legacy_stock_quantity(empty_from):
    assert _convert(4, empty_from) == Decimal("4")


def test_identity_does_not_require_factor():
    # from == stock : aucun facteur requis, même s'il est absent.
    assert _convert(5, "carton", units_per_package=None) == Decimal("5")
    assert _convert(5, "carton", units_per_package=0) == Decimal("5")


# ---------------------------------------------------------------------------
# Normalisation appliquée à toutes les unités du trio
# ---------------------------------------------------------------------------


def test_plural_and_case_variants_sale_to_purchase():
    result = _convert(
        3,
        "Bouteilles",
        stock_unit="CARTONS",
        purchase_unit="Carton",
        sale_unit="BOUTEILLE",
    )
    assert result == Decimal("0.25")


def test_plural_and_case_variants_purchase_to_sale():
    result = _convert(
        2,
        "CARTONS",
        stock_unit="Bouteilles",
        purchase_unit="cartons",
        sale_unit="Bouteille",
    )
    assert result == Decimal("24")


def test_plural_and_case_identity():
    assert _convert(9, "Cartons") == Decimal("9")


def test_whitespace_variants_in_units():
    result = _convert(3, "  bouteilles  ", stock_unit=" carton ")
    assert result == Decimal("0.25")


# ---------------------------------------------------------------------------
# Types acceptés pour quantity / units_per_package
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "quantity,expected",
    [
        (3, Decimal("0.25")),
        (Decimal("3"), Decimal("0.25")),
        ("3", Decimal("0.25")),
        (" 3 ", Decimal("0.25")),
        ("3.0", Decimal("0.25")),
    ],
)
def test_quantity_types_decimal_int_str(quantity, expected):
    assert _convert(quantity, "bouteille") == expected


@pytest.mark.parametrize("factor", [12, Decimal("12"), "12"])
def test_factor_types_decimal_int_str(factor):
    assert _convert(3, "bouteille", units_per_package=factor) == Decimal("0.25")


def test_non_integer_division_result():
    assert _convert(1, "bouteille") == Decimal(1) / Decimal(12)


def test_purchase_to_sale_accepts_decimal_quantity():
    result = convert_to_stock_unit(
        Decimal("1.5"),
        "carton",
        stock_unit="bouteille",
        purchase_unit="carton",
        sale_unit="bouteille",
        units_per_package=12,
    )
    assert result == Decimal("18.0")


# ---------------------------------------------------------------------------
# Refus : facteur absent / invalide
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("factor", [None, 0, -12, Decimal("0"), Decimal("-1"), "-3", "", "douze"])
def test_missing_or_nonpositive_factor_returns_none(factor):
    assert _convert(3, "bouteille", units_per_package=factor) is None


def test_zero_factor_returns_none_on_multiply_too():
    assert (
        convert_to_stock_unit(
            2,
            "carton",
            stock_unit="bouteille",
            purchase_unit="carton",
            sale_unit="bouteille",
            units_per_package=0,
        )
        is None
    )


# ---------------------------------------------------------------------------
# Refus : unité tierce / stock tiers / trio incomplet
# ---------------------------------------------------------------------------


def test_third_unit_from_returns_none():
    # 'kilogramme' n'est ni l'unité d'achat ni l'unité de vente du trio.
    assert _convert(3, "kilogramme") is None


def test_third_unit_stock_returns_none():
    # Stock en kilogrammes, hors du trio carton/bouteille.
    assert _convert(3, "bouteille", stock_unit="kilogramme") is None
    assert (
        convert_to_stock_unit(
            2,
            "carton",
            stock_unit="kilogramme",
            purchase_unit="carton",
            sale_unit="bouteille",
            units_per_package=12,
        )
        is None
    )


def test_undefined_trio_returns_none_for_conversion():
    # Trio incomplet (achat/vente indéfinis) : aucune conversion possible.
    assert _convert(3, "bouteille", purchase_unit=None, sale_unit=None) is None
    assert _convert(3, "bouteille", stock_unit=None) is None
    assert _convert(3, "bouteille", purchase_unit="") is None


def test_identity_beats_third_trio_members():
    # from == stock reste une identité même si achat/vente sont ailleurs.
    assert _convert(6, "kilogramme", stock_unit="kilogrammes") == Decimal("6")


# ---------------------------------------------------------------------------
# Refus : quantité invalide ou <= 0 (totalité, jamais d'exception)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("quantity", [0, -1, Decimal("0"), "-2.5", "0"])
def test_nonpositive_quantity_returns_none(quantity):
    assert _convert(quantity, "bouteille") is None
    # S'applique aussi aux cas hérité et identité.
    assert _convert(quantity, None) is None
    assert _convert(quantity, "carton") is None


@pytest.mark.parametrize(
    "quantity",
    [
        None,
        "",
        "   ",
        "abc",
        "1,5",
        True,
        False,
        1.5,  # float rejeté : seuls Decimal/int/str sont acceptés
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
        "nan",
        "inf",
        [3],
        {"q": 3},
        object(),
    ],
)
def test_invalid_quantity_returns_none_and_never_raises(quantity):
    assert _convert(quantity, "bouteille") is None


@pytest.mark.parametrize("from_unit", [123, 1.5, True, ["carton"], {"u": 1}, object()])
def test_non_string_from_unit_is_not_legacy_and_never_raises(from_unit):
    assert _convert(3, from_unit) is None


@pytest.mark.parametrize("factor", [True, 12.0, [12], {"f": 12}, Decimal("NaN"), object()])
def test_invalid_factor_type_returns_none_and_never_raises(factor):
    # float/bool/objets rejetés pour le facteur comme pour la quantité.
    assert _convert(3, "bouteille", units_per_package=factor) is None


def test_garbage_units_never_raise():
    assert _convert(3, "bouteille", stock_unit=["carton"]) is None
    assert _convert(3, "bouteille", purchase_unit=object()) is None
    assert _convert(3, "bouteille", sale_unit=42) is None
