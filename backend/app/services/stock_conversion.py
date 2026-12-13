"""Conversion pure de quantités entre unités d'un conditionnement (RC1 §5).

Aucune dépendance base de données ni modèle : ce module ne fait que de
l'arithmétique ``Decimal`` sur des chaînes d'unités normalisées. Il est
donc testable isolément et réutilisable par tout site d'appel.

Convention — ``units_per_package``
    Nombre d'unités de VENTE par conditionnement d'ACHAT.
    Exemple : ``purchase_unit="carton"``, ``sale_unit="bouteille"``,
    ``units_per_package=12`` signifie qu'un carton contient 12 bouteilles.

    * vente -> achat (stock = achat) : ``quantity / units_per_package``
      (3 bouteilles = 0,25 carton) ;
    * achat -> vente (stock = vente) : ``quantity * units_per_package``
      (2 cartons = 24 bouteilles).

Règle d'intégration (site d'appel)
    La conversion n'est appliquée que lorsque le trio
    ``(stock_unit, purchase_unit, sale_unit)`` est défini — chaque unité
    non vide après normalisation — et que ``units_per_package`` est un
    nombre strictement positif. Hors cas hérité (``from_unit`` absent,
    voir ci-dessous) et cas d'identité (``from_unit`` déjà égal à
    ``stock_unit``), une unité indéfinie ou hors trio — unité source
    tierce, unité de stock tierce, trio incomplet — fait retourner
    ``None`` par ce helper : le site d'appel DOIT alors traiter ce
    ``None`` comme une erreur d'entrée (rejeter la quantité), et non
    comme une quantité nulle ni comme une unité de stock supposée.

Cas hérité
    ``from_unit`` absent (``None`` ou chaîne vide/blanche) : la quantité
    est supposée déjà exprimée dans l'unité de stock et est retournée
    telle quelle (convertie en ``Decimal``), indépendamment du trio et
    du facteur. C'est le comportement historique des appels qui ne
    renseignaient pas d'unité.

Totalité et domaine valide
    La fonction est totale : elle ne lève jamais d'exception, quelle que
    soit l'entrée. Toute entrée hors domaine retourne ``None`` :

    * quantité absente, non numérique, de type non accepté
      (seuls ``Decimal``, ``int`` et ``str`` numérique sont acceptés ;
      ``bool`` et ``float`` sont rejetés), non finie (NaN/infini), ou
      ``<= 0`` — une quantité nulle ou négative n'a pas de conversion
      de stock valide, donc ``None`` ;
    * facteur ``units_per_package`` absent, non numérique, de type non
      accepté, non fini ou ``<= 0``, lorsqu'une vraie conversion (ni
      héritée ni identité) serait nécessaire ;
    * unité source ou de stock tierce / trio incomplet (voir ci-dessus).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

__all__ = ["convert_to_stock_unit", "normalize_unit_key"]

_WHITESPACE_RUN = re.compile(r"\s+")


def normalize_unit_key(unit: str | None) -> str | None:
    """Normalise une unité en clé de comparaison, ou ``None`` si absente.

    Normalisation : ``strip``, passage en minuscules, collapse de toute
    séquence d'espaces internes en une seule espace, puis retrait d'UN
    seul ``s`` final si la longueur résultante est > 3 (pluriel simple :
    ``bouteilles`` -> ``bouteille``, ``sacs`` -> ``sac``, ``CARTONS`` ->
    ``carton`` ; ``bus`` (len 3) reste inchangé).

    ``None``, chaîne vide ou blanche, et tout type non ``str`` donnent
    ``None`` (la fonction ne lève jamais).
    """
    if not isinstance(unit, str):
        return None
    collapsed = _WHITESPACE_RUN.sub(" ", unit.strip().lower())
    if not collapsed:
        return None
    if len(collapsed) > 3 and collapsed.endswith("s"):
        collapsed = collapsed[:-1]
    return collapsed or None


def _to_decimal(value: object) -> Decimal | None:
    """Convertit Decimal/int/str numérique en Decimal fini, sinon None.

    Rejette ``bool`` (sous-classe de ``int``), ``float`` (imprécision
    binaire inadaptée aux quantités de stock), les types quelconques,
    les chaînes non numériques ou vides, et les valeurs non finies
    (NaN, infinis). Ne lève jamais.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            result = Decimal(text)
        except InvalidOperation:
            return None
    else:
        return None
    return result if result.is_finite() else None


def convert_to_stock_unit(
    quantity: Decimal | int | str,
    from_unit: str | None,
    *,
    stock_unit: str | None,
    purchase_unit: str | None,
    sale_unit: str | None,
    units_per_package: Decimal | int | str | None,
) -> Decimal | None:
    """Convertit ``quantity`` exprimée en ``from_unit`` dans ``stock_unit``.

    Retourne la quantité convertie en ``Decimal``, ou ``None`` si la
    conversion est impossible ou l'entrée invalide (voir le docstring
    du module pour le domaine valide et la règle d'intégration).
    Ne lève jamais d'exception.

    Ordre des cas :

    1. quantité invalide ou ``<= 0`` -> ``None`` ;
    2. ``from_unit`` absent (``None``/vide) -> quantité héritée, déjà
       supposée en unité de stock ;
    3. ``from_unit`` normalisée égale à ``stock_unit`` normalisée ->
       quantité inchangée (aucun facteur requis) ;
    4. facteur absent ou ``<= 0`` -> ``None`` ;
    5. vente -> achat : quantité / facteur ;
    6. achat -> vente : quantité * facteur ;
    7. tout autre cas (unité source tierce, stock tiers, trio
       incomplet) -> ``None``.
    """
    try:
        qty = _to_decimal(quantity)
        if qty is None or qty <= 0:
            return None

        # Cas hérité : unité source absente = unité de stock supposée.
        # Un type non-str et non-None est une entrée invalide, pas un cas hérité.
        if from_unit is None:
            return qty
        if not isinstance(from_unit, str):
            return None
        from_key = normalize_unit_key(from_unit)
        if from_key is None:
            return qty

        stock_key = normalize_unit_key(stock_unit)

        # Identité : déjà dans l'unité de stock, aucun facteur requis.
        if stock_key is not None and from_key == stock_key:
            return qty

        factor = _to_decimal(units_per_package)
        if factor is None or factor <= 0:
            return None

        purchase_key = normalize_unit_key(purchase_unit)
        sale_key = normalize_unit_key(sale_unit)

        # Vente -> achat : e.g. 3 bouteilles / 12 par carton = 0.25 carton.
        if from_key == sale_key and stock_key == purchase_key:
            return qty / factor
        # Achat -> vente : e.g. 2 cartons * 12 bouteilles = 24 bouteilles.
        if from_key == purchase_key and stock_key == sale_key:
            return qty * factor
        return None
    except Exception:  # fonction totale : jamais d'exception pour l'appelant
        return None
